"""Fila fiscal persistente; cobertura de NSU não comprova completude do período."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from pari_sdk.contracts import ConnectorError
from pari_sdk.fiscal import document_metadata


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class FiscalService:
    def __init__(self, db, directory: Path, *, company, audit, transport):
        self.db, self.directory, self.company, self.audit, self.transport = db, directory, company, audit, transport
        db.executescript('''
          CREATE TABLE IF NOT EXISTS fiscal_cursors (
            tax_id TEXT PRIMARY KEY,last_nsu TEXT NOT NULL,max_nsu TEXT,next_allowed TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS fiscal_jobs (
            id TEXT PRIMARY KEY,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,tax_id TEXT NOT NULL,
            period_from TEXT NOT NULL,period_to TEXT NOT NULL,state TEXT NOT NULL,nsu TEXT NOT NULL,
            status_code TEXT,error_code TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE UNIQUE INDEX IF NOT EXISTS fiscal_one_pending_company ON fiscal_jobs(tax_id)
            WHERE state IN ('queued','running');
          CREATE TABLE IF NOT EXISTS fiscal_documents (
            id TEXT PRIMARY KEY,tax_id TEXT NOT NULL,nsu TEXT NOT NULL,schema_name TEXT NOT NULL,
            sha256 TEXT NOT NULL,size INTEGER NOT NULL,metadata_json TEXT NOT NULL,created_at TEXT NOT NULL,
            UNIQUE(tax_id,nsu),UNIQUE(tax_id,sha256)
          );
          CREATE TABLE IF NOT EXISTS fiscal_document_sources (
            document_id TEXT NOT NULL REFERENCES fiscal_documents(id),job_id TEXT NOT NULL REFERENCES fiscal_jobs(id),
            observed_at TEXT NOT NULL,PRIMARY KEY(document_id,job_id)
          );
          CREATE TABLE IF NOT EXISTS fiscal_coverage_gaps (
            id TEXT PRIMARY KEY,tax_id TEXT NOT NULL,from_nsu TEXT NOT NULL,to_nsu TEXT NOT NULL,
            reason TEXT NOT NULL,created_at TEXT NOT NULL
          );
        ''')
        for table,column in [('fiscal_cursors','server_nsu'),('fiscal_jobs','response_id'),('fiscal_jobs','response_sha256')]:
            if column not in {r[1] for r in db.execute('PRAGMA table_info('+table+')')}:
                db.execute('ALTER TABLE '+table+' ADD COLUMN '+column+' TEXT')

    @staticmethod
    def keys(payload, required, optional=frozenset()):
        if not isinstance(payload, dict) or not required<=set(payload) or set(payload)-required-optional:
            raise ConnectorError(code='FISCAL_REQUEST_INVALID')

    def scope(self, payload):
        for name in ('source_instance_id', 'company_code'):
            if not isinstance(payload.get(name), str) or not 1 <= len(payload[name]) <= 128:
                raise ConnectorError(code='FISCAL_REQUEST_INVALID')
        return self.company(payload['source_instance_id'], payload['company_code'])

    def recover(self):
        cutoff=(datetime.now(timezone.utc)-timedelta(seconds=120)).isoformat()
        self.db.execute("UPDATE fiscal_jobs SET state='interrupted',error_code='FISCAL_RESULT_UNKNOWN',updated_at=? WHERE state='running' AND updated_at<?",(timestamp(),cutoff))

    def document_file(self,payload):
        self.keys(payload,{'source_instance_id','company_code','document_id'})
        company=self.scope(payload)
        row=self.db.execute('SELECT sha256,size FROM fiscal_documents WHERE id=? AND tax_id=?',(payload['document_id'],company['tax_id'])).fetchone()
        if not row:raise ConnectorError(code='FISCAL_DOCUMENT_NOT_FOUND')
        return dict(row)

    def adopt_server_cursor(self,payload):
        self.keys(payload,{'source_instance_id','company_code','acknowledge_history_gap'})
        if payload['acknowledge_history_gap'] is not True:
            raise ConnectorError(code='FISCAL_HISTORY_GAP_ACKNOWLEDGEMENT_REQUIRED')
        company=self.scope(payload)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            cursor=self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?',(company['tax_id'],)).fetchone()
            pending=self.db.execute("SELECT 1 FROM fiscal_jobs WHERE tax_id=? AND state IN ('queued','running')",(company['tax_id'],)).fetchone()
            if pending or not cursor or not cursor['server_nsu'] or not cursor['server_nsu']>cursor['last_nsu']:
                raise ConnectorError(code='FISCAL_SERVER_CURSOR_NOT_AVAILABLE')
            gap=str(uuid4())
            self.db.execute('INSERT INTO fiscal_coverage_gaps VALUES(?,?,?,?,?,?)',(gap,company['tax_id'],cursor['last_nsu'],cursor['server_nsu'],'other-consumer-history-not-verified',timestamp()))
            self.db.execute('UPDATE fiscal_cursors SET last_nsu=?,server_nsu=NULL WHERE tax_id=?',(cursor['server_nsu'],company['tax_id']))
            self.audit('fiscal.cursor.adopted-with-history-gap',gap)
            self.db.execute('COMMIT')
            return {'adopted':True,'history_gap':True,'next_allowed':cursor['next_allowed']}
        except Exception:
            self.db.execute('ROLLBACK');raise

    def enqueue(self, payload):
        self.keys(payload, {'source_instance_id', 'company_code', 'period_from', 'period_to', 'authorized'})
        if payload['authorized'] is not True:
            raise ConnectorError(code='FISCAL_AUTHORIZATION_REQUIRED')
        company = self.scope(payload)
        self.recover()
        try:
            start, end = date.fromisoformat(payload['period_from']), date.fromisoformat(payload['period_to'])
            if start > end or end > date.today() or (end - start).days > 366:
                raise ValueError()
        except (ValueError, TypeError):
            raise ConnectorError(code='FISCAL_PERIOD_INVALID') from None
        self.db.execute('BEGIN IMMEDIATE')
        try:
            pending = self.db.execute("SELECT id,state FROM fiscal_jobs WHERE tax_id=? AND state IN ('queued','running')", (company['tax_id'],)).fetchone()
            if pending:
                self.db.execute('COMMIT')
                return dict(pending)
            self.db.execute('INSERT OR IGNORE INTO fiscal_cursors(tax_id,last_nsu,max_nsu,next_allowed) VALUES(?,?,NULL,?)', (company['tax_id'], '0' * 15, timestamp()))
            cursor = self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?', (company['tax_id'],)).fetchone()
            if cursor['next_allowed'] > timestamp():
                raise ConnectorError(code='FISCAL_COOLDOWN_ACTIVE')
            identifier = str(uuid4())
            self.db.execute('INSERT INTO fiscal_jobs(id,source_instance_id,company_code,tax_id,period_from,period_to,state,nsu,status_code,error_code,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,NULL,NULL,?,?)',
                (identifier,payload['source_instance_id'],payload['company_code'],company['tax_id'],start.isoformat(),end.isoformat(),'queued',cursor['last_nsu'],timestamp(),timestamp()))
            self.audit('fiscal.collection.authorized', identifier)
            self.db.execute('COMMIT')
            return {'id': identifier, 'state': 'queued'}
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def snapshot(self, payload):
        self.keys(payload, {'source_instance_id', 'company_code', 'period_from', 'period_to'}, {'before_nsu'})
        company = self.scope(payload)
        self.recover()
        for name in ('period_from', 'period_to'):
            try: date.fromisoformat(payload[name])
            except (ValueError,TypeError): raise ConnectorError(code='FISCAL_PERIOD_INVALID') from None
        before=payload.get('before_nsu')
        if before is not None and (not isinstance(before,str) or not re.fullmatch(r'\d{15}',before)):
            raise ConnectorError(code='FISCAL_CURSOR_INVALID')
        jobs = [dict(r) for r in self.db.execute('SELECT * FROM fiscal_jobs WHERE source_instance_id=? AND company_code=? ORDER BY created_at DESC LIMIT 100', (payload['source_instance_id'],payload['company_code']))]
        documents = []
        rows=self.db.execute('''SELECT id,nsu,schema_name,sha256,size,metadata_json FROM fiscal_documents
            WHERE tax_id=? AND (? IS NULL OR nsu<?)
              AND (json_extract(metadata_json,'$.issued_on') IS NULL
                   OR json_extract(metadata_json,'$.issued_on') BETWEEN ? AND ?)
            ORDER BY nsu DESC LIMIT 201''',(company['tax_id'],before,before,payload['period_from'],payload['period_to'])).fetchall()
        for row in rows[:200]:
            row = dict(row); metadata = json.loads(row.pop('metadata_json'))
            documents.append({**row, **metadata})
        cursor = self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?', (company['tax_id'],)).fetchone()
        gaps=[dict(r) for r in self.db.execute('SELECT from_nsu,to_nsu,reason,created_at FROM fiscal_coverage_gaps WHERE tax_id=? ORDER BY created_at DESC LIMIT 100',(company['tax_id'],))]
        return {'jobs': jobs, 'documents': documents, 'cursor': dict(cursor) if cursor else None,'coverage_gaps':gaps,
                'period_complete': False, 'coverage': 'not-queried' if not cursor else 'partial-distribution',
                'limit': 200, 'limited': len(rows)>200, 'next_cursor':documents[-1]['nsu'] if len(rows)>200 else None}

    def reprocess(self,payload):
        return self.run(payload,from_cache=True)

    def run(self, payload, *, from_cache=False):
        self.keys(payload, {'id'})
        job = self.db.execute('SELECT * FROM fiscal_jobs WHERE id=?', (payload['id'],)).fetchone()
        if not job:
            raise ConnectorError(code='FISCAL_JOB_NOT_FOUND')
        job = dict(job)
        if from_cache and job['state'] in {'blocked','interrupted'}:
            if not job['response_id'] or not job['response_sha256']:
                raise ConnectorError(code='FISCAL_CACHED_RESPONSE_REQUIRED')
        elif job['state'] != 'queued' or from_cache:
            return {'id': job['id'], 'state': job['state']}
        try:
            company = self.scope(job)
        except ConnectorError as error:
            self.db.execute("UPDATE fiscal_jobs SET state='blocked',error_code=?,updated_at=? WHERE id=? AND state=?",(error.code,timestamp(),job['id'],job['state']))
            return {'id':job['id'],'state':'blocked','error_code':error.code}
        if company['tax_id'] != job['tax_id']:
            raise ConnectorError(code='FISCAL_COMPANY_CHANGED')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            claimed = self.db.execute("UPDATE fiscal_jobs SET state='running',updated_at=? WHERE id=? AND state=?", (timestamp(), job['id'],job['state'])).rowcount
            if not claimed:
                raise ConnectorError(code='FISCAL_JOB_ALREADY_RUNNING')
            cursor = self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?', (job['tax_id'],)).fetchone()
            if (not from_cache and cursor['next_allowed'] > timestamp()) or cursor['last_nsu'] != job['nsu']:
                raise ConnectorError(code='FISCAL_COOLDOWN_ACTIVE')
            # Uma falha de rede pode ter consumido a consulta: nunca repetir automaticamente.
            cooldown = cursor['next_allowed'] if from_cache else (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            if not from_cache:
                self.db.execute('UPDATE fiscal_cursors SET next_allowed=? WHERE tax_id=?', (cooldown, job['tax_id']))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        try:
            if from_cache:
                if not re.fullmatch(r'[a-f0-9-]{36}',job['response_id']):
                    raise ConnectorError(code='FISCAL_HANDOFF_INVALID')
                cached=self.directory/'FiscalIncoming'/(job['response_id']+'.json')
                handoff={'id':job['response_id'],'sha256':job['response_sha256'],'size':cached.lstat().st_size}
            else:
                if self.transport is None:
                    raise ConnectorError(code='FISCAL_HOST_REQUIRED')
                handoff = self.transport.fiscal_call({'source_instance_id':job['source_instance_id'],'company_code':job['company_code'],
                    'tax_id':job['tax_id'],'nsu':job['nsu']})
            if set(handoff) != {'id','sha256','size'} or not re.fullmatch(r'[a-f0-9-]{36}', handoff['id']) or type(handoff['size']) is not int or not 0 < handoff['size'] <= 12 * 1024 * 1024:
                raise ConnectorError(code='FISCAL_HANDOFF_INVALID')
            incoming = self.directory/'FiscalIncoming'/(handoff['id']+'.json')
            # O canal nativo grava em diretório privado; conferir arquivo e hash antes de usar.
            stat = incoming.lstat()
            if incoming.is_symlink() or not incoming.is_file() or stat.st_nlink != 1 or stat.st_size != handoff['size']:
                raise ConnectorError(code='FISCAL_HANDOFF_INVALID')
            with incoming.open('rb') as source:
                content = source.read(12*1024*1024+1)
            if len(content)!=handoff['size']:
                raise ConnectorError(code='FISCAL_HANDOFF_INVALID')
            if hashlib.sha256(content).hexdigest() != handoff['sha256']:
                raise ConnectorError(code='FISCAL_HANDOFF_INVALID')
            self.db.execute("UPDATE fiscal_jobs SET response_id=?,response_sha256=? WHERE id=? AND state='running'",(handoff['id'],handoff['sha256'],job['id']))
            result = json.loads(content)
            status = result.get('status')
            if from_cache and status not in {'137','138'}:
                raise ConnectorError(code='FISCAL_CACHE_NOT_REPROCESSABLE')
            if status not in {'137','138','656'} or not isinstance(result.get('documents'),list) or len(result['documents']) > 50:
                raise ConnectorError(code='FISCAL_UPSTREAM_REJECTED')
            last, maximum = result.get('last_nsu'), result.get('max_nsu')
            if status in {'137','138'} and (not isinstance(last,str) or not isinstance(maximum,str) or not re.fullmatch(r'\d{15}',last) or not re.fullmatch(r'\d{15}',maximum) or not job['nsu'] <= last <= maximum):
                raise ConnectorError(code='FISCAL_CURSOR_INVALID')
            if (status != '138' and result['documents']) or (status == '138' and not result['documents']):
                raise ConnectorError(code='FISCAL_RESPONSE_INVALID')
            validated = []
            previous = job['nsu']
            for document in result['documents']:
                nsu, schema, xml = document['nsu'],document['schema'],document['xml'].encode('utf-8')
                if not isinstance(nsu,str) or not re.fullmatch(r'\d{15}',nsu) or not previous < nsu <= last:
                    raise ConnectorError(code='FISCAL_CURSOR_INVALID')
                previous = nsu
                metadata = document_metadata(xml,schema,job['tax_id'])
                digest = hashlib.sha256(xml).hexdigest()
                validated.append((nsu,schema,xml,metadata,digest))
            if self.scope(job)['tax_id'] != job['tax_id']:
                raise ConnectorError(code='FISCAL_COMPANY_CHANGED')
            destination = self.directory/'FiscalDocuments'
            destination.mkdir(exist_ok=True)
            for _,_,xml,_,digest in validated:
                target = destination/(digest+'.xml')
                if not target.exists():
                    with target.open('xb') as file:
                        file.write(xml); file.flush(); os.fsync(file.fileno())
                if target.is_symlink() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                    raise ConnectorError(code='FISCAL_STORAGE_INVALID')
            self.db.execute('BEGIN IMMEDIATE')
            try:
                for nsu,schema,xml,metadata,digest in validated:
                    existing = self.db.execute('SELECT id,sha256 FROM fiscal_documents WHERE tax_id=? AND nsu=?',(job['tax_id'],nsu)).fetchone()
                    if existing and existing['sha256'] != digest:
                        raise ConnectorError(code='FISCAL_NSU_CONTENT_CHANGED')
                    self.db.execute('INSERT OR IGNORE INTO fiscal_documents VALUES(?,?,?,?,?,?,?,?)',
                        (str(uuid4()),job['tax_id'],nsu,schema,digest,len(xml),json.dumps(metadata),timestamp()))
                    row = self.db.execute('SELECT id FROM fiscal_documents WHERE tax_id=? AND sha256=?',(job['tax_id'],digest)).fetchone()
                    self.db.execute('INSERT OR IGNORE INTO fiscal_document_sources VALUES(?,?,?)',(row['id'],job['id'],timestamp()))
                if status in {'137','138'}:
                    next_allowed = timestamp() if not from_cache and status == '138' and last < maximum else cooldown
                    self.db.execute('UPDATE fiscal_cursors SET last_nsu=?,max_nsu=?,next_allowed=? WHERE tax_id=?',(last,maximum,next_allowed,job['tax_id']))
                elif status=='656' and isinstance(last,str) and re.fullmatch(r'\d{15}',last) and last>job['nsu']:
                    self.db.execute('UPDATE fiscal_cursors SET server_nsu=? WHERE tax_id=?',(last,job['tax_id']))
                state = 'cooldown' if status == '656' else 'succeeded'
                self.db.execute('UPDATE fiscal_jobs SET state=?,status_code=?,error_code=NULL,updated_at=?,response_id=?,response_sha256=? WHERE id=?',(state,status,timestamp(),handoff['id'],handoff['sha256'],job['id']))
                self.audit('fiscal.cache.reprocessed' if from_cache else 'fiscal.collection.result',job['id'],status)
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK'); raise
            return {'id':job['id'],'state':state,'status_code':status,'documents':len(validated),'period_complete':False}
        except Exception as error:
            code = error.code if isinstance(error,ConnectorError) else 'FISCAL_COLLECTION_FAILED'
            self.db.execute("UPDATE fiscal_jobs SET state='blocked',error_code=?,updated_at=? WHERE id=?",(code,timestamp(),job['id']))
            self.audit('fiscal.collection.blocked',job['id'],code)
            return {'id':job['id'],'state':'blocked','error_code':code}
