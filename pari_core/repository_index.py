"""Índice de metadados e vínculos de pastas; nenhum conteúdo é lido aqui."""
from datetime import datetime,timedelta,timezone
import json
import time
from uuid import uuid4

from pari_sdk.contracts import ConnectorError
from .repositories import timestamp


class RepositoryIndex:
    def __init__(self,repositories):
        self.repositories=repositories;self.db=repositories.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS repository_folder_mappings (
            id TEXT PRIMARY KEY,repository_id TEXT NOT NULL,folder_id TEXT NOT NULL,source_instance_id TEXT NOT NULL,
            company_code TEXT NOT NULL,enabled INTEGER NOT NULL,created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS repository_index_jobs (
            id TEXT PRIMARY KEY,repository_id TEXT NOT NULL,state TEXT NOT NULL,pending_json TEXT NOT NULL,
            seen_json TEXT NOT NULL,pages INTEGER NOT NULL,lease_token TEXT,lease_until TEXT,error_code TEXT,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS repository_index_pending (
            job_id TEXT NOT NULL,resource_id TEXT NOT NULL,parent_id TEXT NOT NULL,name TEXT NOT NULL,
            size INTEGER NOT NULL,version TEXT NOT NULL,PRIMARY KEY(job_id,resource_id)
          );
          CREATE TABLE IF NOT EXISTS repository_index_entries (
            repository_id TEXT NOT NULL,resource_id TEXT NOT NULL,parent_id TEXT NOT NULL,name TEXT NOT NULL,
            size INTEGER NOT NULL,version TEXT NOT NULL,available INTEGER NOT NULL,observed_at TEXT NOT NULL,
            PRIMARY KEY(repository_id,resource_id)
          );
          CREATE TABLE IF NOT EXISTS repository_delta_state(repository_id TEXT PRIMARY KEY,cursor TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS repository_index_deleted(job_id TEXT NOT NULL,resource_id TEXT NOT NULL,PRIMARY KEY(job_id,resource_id));
        ''')
        columns={r[1] for r in self.db.execute('PRAGMA table_info(repository_index_jobs)')}
        if 'strategy' not in columns:self.db.execute("ALTER TABLE repository_index_jobs ADD COLUMN strategy TEXT NOT NULL DEFAULT 'walk'")
        if 'delta_cursor' not in columns:self.db.execute('ALTER TABLE repository_index_jobs ADD COLUMN delta_cursor TEXT')

    def mappings(self,payload):
        self.repositories._keys(payload,{'id'})
        self.repositories._row(payload['id'])
        return {'mappings':[dict(r) for r in self.db.execute('SELECT folder_id,source_instance_id,company_code,created_at FROM repository_folder_mappings WHERE repository_id=? AND enabled=1',(payload['id'],))]}

    def map_folder(self,payload,*,preserve_other_company=False,configuration_hash=None):
        self.repositories._keys(payload,{'id','folder_id','source_instance_id','company_code'})
        self.repositories._company(payload['source_instance_id'],payload['company_code'])
        provider,context=self.repositories._adapter(payload['id'])
        provider.list_directory(context,folder_id=payload['folder_id'])
        self.db.execute('BEGIN IMMEDIATE')
        try:
            if preserve_other_company and self.db.execute('''SELECT 1 FROM repository_folder_mappings WHERE repository_id=? AND folder_id=? AND enabled=1
                AND (source_instance_id<>? OR company_code<>?)''',(payload['id'],payload['folder_id'],payload['source_instance_id'],payload['company_code'])).fetchone():
                raise ConnectorError(code='WORKFLOW_DISCOVERY_MAPPING_CONFLICT')
            before=configuration_hash() if configuration_hash else None
            self.db.execute('UPDATE repository_folder_mappings SET enabled=0 WHERE repository_id=? AND folder_id=?',(payload['id'],payload['folder_id']))
            self.db.execute('INSERT INTO repository_folder_mappings VALUES(?,?,?,?,?,1,?)',
                (str(uuid4()),payload['id'],payload['folder_id'],payload['source_instance_id'],payload['company_code'],timestamp()))
            self.repositories.audit('repository.folder.mapped',payload['id'])
            after=configuration_hash() if configuration_hash else None
            self.db.execute('COMMIT')
        except Exception:self.db.execute('ROLLBACK');raise
        return {'mapped':True,'identity_verified':False,**({'configuration_before':before,'configuration_after':after} if configuration_hash else {})}

    def enqueue(self,payload):
        self.repositories._keys(payload,{'id'})
        self.repositories._adapter(payload['id'])
        previous=self.db.execute("SELECT id,state FROM repository_index_jobs WHERE repository_id=? AND state IN ('queued','running') ORDER BY created_at DESC LIMIT 1",(payload['id'],)).fetchone()
        if previous:return dict(previous)
        identifier=str(uuid4());now=timestamp()
        strategy='probe' if self.repositories._row(payload['id'])['provider']=='microsoft365' else 'walk'
        self.db.execute('''INSERT INTO repository_index_jobs
            (id,repository_id,state,pending_json,seen_json,pages,created_at,updated_at,strategy) VALUES(?,?,'queued',?,'[]',0,?,?,?)''',
            (identifier,payload['id'],json.dumps([{'folder':'','depth':0,'cursor':None}]),now,now,strategy))
        self.repositories.audit('repository.index.queued',identifier)
        return {'id':identifier,'state':'queued'}

    def jobs(self,payload):
        self.repositories._keys(payload,set())
        return {'jobs':[dict(r) for r in self.db.execute('''SELECT j.id,j.repository_id,j.state,j.pages,j.error_code,j.lease_until,
            r.label AS repository_label FROM repository_index_jobs j JOIN document_repositories r ON r.id=j.repository_id
            ORDER BY j.created_at DESC LIMIT 100''')]}

    def resources(self,payload):
        self.repositories._keys(payload,{'id'},{'query'})
        self.repositories._row(payload['id'])
        query=payload.get('query','')
        if not isinstance(query,str) or len(query)>100:raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        rows=self.db.execute('''SELECT resource_id,parent_id,name,size,version,available,observed_at FROM repository_index_entries
            WHERE repository_id=? AND name LIKE ? ORDER BY name,resource_id LIMIT 100''',(payload['id'],'%'+query+'%'))
        counts=self.db.execute('''SELECT COUNT(*) AS known,SUM(CASE WHEN available=1 THEN 1 ELSE 0 END) AS available
            FROM repository_index_entries WHERE repository_id=?''',(payload['id'],)).fetchone()
        return {'resources':[dict(r) for r in rows],'known':counts['known'],'available':counts['available'] if counts['known'] else None,
                'source_content_read':False}

    def resume(self,payload):
        self.repositories._keys(payload,{'id'})
        now=timestamp()
        changed=self.db.execute("UPDATE repository_index_jobs SET state='queued',lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=? AND state='running' AND lease_until<?",(now,payload['id'],now)).rowcount
        if not changed:raise ConnectorError(code='REPOSITORY_INDEX_NOT_RESUMABLE')
        return {'queued':True}

    def run(self,payload):
        self.repositories._keys(payload,{'id'})
        token=str(uuid4());now=timestamp();until=(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat()
        claimed=self.db.execute("UPDATE repository_index_jobs SET state='running',lease_token=?,lease_until=?,updated_at=? WHERE id=? AND state='queued'",(token,until,now,payload['id'])).rowcount
        if not claimed:raise ConnectorError(code='REPOSITORY_JOB_NOT_QUEUED')
        job=dict(self.db.execute('SELECT * FROM repository_index_jobs WHERE id=?',(payload['id'],)).fetchone())
        try:
            provider,context=self.repositories._adapter(job['repository_id'])
            if job['strategy']!='walk':
                result=self._delta(job,token,provider,context)
                if result is not None:return result
            pending=json.loads(job['pending_json']);seen=set(json.loads(job['seen_json']));started=time.monotonic();pages=0
            while pending and pages<50 and time.monotonic()-started<80:
                current=pending.pop(0)
                if current['depth']>64 or len(seen)>10000:raise ConnectorError(code='REPOSITORY_INDEX_FOLDER_LIMIT')
                page=provider.list_directory(context,folder_id=current['folder'],cursor=current['cursor'])
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    owned=self.db.execute("SELECT 1 FROM repository_index_jobs WHERE id=? AND state='running' AND lease_token=? AND lease_until>?",(job['id'],token,timestamp())).fetchone()
                    if not owned:raise ConnectorError(code='REPOSITORY_JOB_LEASE_EXPIRED')
                    for resource in page.resources.resources:
                        self.db.execute('INSERT OR REPLACE INTO repository_index_pending VALUES(?,?,?,?,?,?)',
                            (job['id'],resource.resource_id,page.folder_id,resource.name,resource.size,resource.version or ''))
                    for folder in page.folders:
                        if folder['id'] not in seen:
                            seen.add(folder['id']);pending.append({'folder':folder['id'],'depth':current['depth']+1,'cursor':None})
                    if page.resources.next_cursor:pending.insert(0,{**current,'cursor':page.resources.next_cursor})
                    pages+=1;job['pages']+=1
                    if self.db.execute('SELECT COUNT(*) FROM repository_index_pending WHERE job_id=?',(job['id'],)).fetchone()[0]>100000:
                        raise ConnectorError(code='REPOSITORY_INDEX_RESOURCE_LIMIT')
                    self.db.execute('UPDATE repository_index_jobs SET pending_json=?,seen_json=?,pages=?,updated_at=? WHERE id=?',
                        (json.dumps(pending),json.dumps(sorted(seen)),job['pages'],timestamp(),job['id']))
                    self.db.execute('COMMIT')
                except Exception:self.db.execute('ROLLBACK');raise
            if pending:
                self.db.execute("UPDATE repository_index_jobs SET state='queued',lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=? AND lease_token=?",(timestamp(),job['id'],token))
                return {'state':'queued','pages':job['pages'],'source_content_read':False}
            self.db.execute('BEGIN IMMEDIATE')
            try:
                owned=self.db.execute("SELECT 1 FROM repository_index_jobs WHERE id=? AND state='running' AND lease_token=? AND lease_until>?",(job['id'],token,timestamp())).fetchone()
                if not owned:raise ConnectorError(code='REPOSITORY_JOB_LEASE_EXPIRED')
                self.db.execute('UPDATE repository_index_entries SET available=0 WHERE repository_id=?',(job['repository_id'],))
                for row in self.db.execute('SELECT * FROM repository_index_pending WHERE job_id=?',(job['id'],)).fetchall():
                    self.db.execute('''INSERT INTO repository_index_entries VALUES(?,?,?,?,?,?,1,?) ON CONFLICT(repository_id,resource_id)
                        DO UPDATE SET parent_id=excluded.parent_id,name=excluded.name,size=excluded.size,version=excluded.version,available=1,observed_at=excluded.observed_at''',
                        (job['repository_id'],row['resource_id'],row['parent_id'],row['name'],row['size'],row['version'],timestamp()))
                self.db.execute("UPDATE repository_index_jobs SET state='succeeded',lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=? AND lease_token=?",(timestamp(),job['id'],token))
                self.db.execute('DELETE FROM repository_index_pending WHERE job_id=?',(job['id'],))
                self.repositories.audit('repository.index.completed',job['id'])
                self.db.execute('COMMIT')
            except Exception:self.db.execute('ROLLBACK');raise
            return {'state':'succeeded','pages':job['pages'],'source_content_read':False}
        except Exception as error:
            code=error.code if isinstance(error,ConnectorError) else 'REPOSITORY_INDEX_FAILED'
            self.db.execute("UPDATE repository_index_jobs SET state='failed',error_code=?,updated_at=? WHERE id=? AND lease_token=?",(code,timestamp(),job['id'],token))
            return {'state':'failed','error_code':code,'source_content_read':False}

    def _delta(self,job,token,provider,context):
        previous=self.db.execute('SELECT cursor FROM repository_delta_state WHERE repository_id=?',(job['repository_id'],)).fetchone()
        pending=json.loads(job['pending_json'])
        cursor=pending[0].get('delta') if job['strategy'].startswith('delta-') else previous['cursor'] if previous else None
        initial=job['strategy']=='delta-initial' or (job['strategy']=='probe' and previous is None)
        started=time.monotonic();pages=0
        while pages<50 and time.monotonic()-started<80:
            page=provider.changes(context,cursor=cursor)
            if page.get('supported') is not True:
                self.db.execute('DELETE FROM repository_index_pending WHERE job_id=?',(job['id'],))
                self.db.execute('DELETE FROM repository_index_deleted WHERE job_id=?',(job['id'],))
                self.db.execute('DELETE FROM repository_delta_state WHERE repository_id=?',(job['repository_id'],))
                self.db.execute("UPDATE repository_index_jobs SET strategy='walk',pending_json=?,updated_at=? WHERE id=? AND lease_token=?",
                    (json.dumps([{'folder':'','depth':0,'cursor':None}]),timestamp(),job['id'],token))
                job['pending_json']=json.dumps([{'folder':'','depth':0,'cursor':None}]);job['strategy']='walk'
                return None
            self.db.execute('BEGIN IMMEDIATE')
            try:
                owned=self.db.execute("SELECT 1 FROM repository_index_jobs WHERE id=? AND state='running' AND lease_token=? AND lease_until>?",(job['id'],token,timestamp())).fetchone()
                if not owned:raise ConnectorError(code='REPOSITORY_JOB_LEASE_EXPIRED')
                for resource in page['resources']:
                    self.db.execute('INSERT OR REPLACE INTO repository_index_pending VALUES(?,?,?,?,?,?)',
                        (job['id'],resource['resource_id'],resource['parent_id'],resource['name'],resource['size'],resource['version']))
                    self.db.execute('DELETE FROM repository_index_deleted WHERE job_id=? AND resource_id=?',(job['id'],resource['resource_id']))
                for identifier in page['deleted_ids']:
                    self.db.execute('INSERT OR IGNORE INTO repository_index_deleted VALUES(?,?)',(job['id'],identifier))
                    self.db.execute('DELETE FROM repository_index_pending WHERE job_id=? AND resource_id=?',(job['id'],identifier))
                pages+=1;job['pages']+=1;cursor=page.get('next_cursor')
                if not cursor:
                    if not page.get('delta_cursor'):raise ConnectorError(code='CLOUD_DELTA_CURSOR_REQUIRED')
                    if initial:self.db.execute('UPDATE repository_index_entries SET available=0 WHERE repository_id=?',(job['repository_id'],))
                    for r in self.db.execute('SELECT * FROM repository_index_pending WHERE job_id=?',(job['id'],)).fetchall():
                        self.db.execute('''INSERT INTO repository_index_entries VALUES(?,?,?,?,?,?,1,?) ON CONFLICT(repository_id,resource_id)
                            DO UPDATE SET parent_id=excluded.parent_id,name=excluded.name,size=excluded.size,version=excluded.version,available=1,observed_at=excluded.observed_at''',
                            (job['repository_id'],r['resource_id'],r['parent_id'],r['name'],r['size'],r['version'],timestamp()))
                    self.db.execute('UPDATE repository_index_entries SET available=0 WHERE repository_id=? AND resource_id IN (SELECT resource_id FROM repository_index_deleted WHERE job_id=?)',(job['repository_id'],job['id']))
                    self.db.execute('INSERT INTO repository_delta_state VALUES(?,?) ON CONFLICT(repository_id) DO UPDATE SET cursor=excluded.cursor',(job['repository_id'],page['delta_cursor']))
                    self.db.execute("UPDATE repository_index_jobs SET state='succeeded',pages=?,strategy=?,lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=?",
                        (job['pages'],'delta-initial' if initial else 'delta-update',timestamp(),job['id']))
                    self.db.execute('DELETE FROM repository_index_pending WHERE job_id=?',(job['id'],));self.db.execute('DELETE FROM repository_index_deleted WHERE job_id=?',(job['id'],))
                else:
                    count=self.db.execute('SELECT COUNT(*) FROM repository_index_pending WHERE job_id=?',(job['id'],)).fetchone()[0]
                    if count>100000:raise ConnectorError(code='REPOSITORY_INDEX_RESOURCE_LIMIT')
                    self.db.execute('UPDATE repository_index_jobs SET strategy=?,pending_json=?,pages=?,updated_at=? WHERE id=?',
                        ('delta-initial' if initial else 'delta-update',json.dumps([{'delta':cursor}]),job['pages'],timestamp(),job['id']))
                self.db.execute('COMMIT')
            except Exception:self.db.execute('ROLLBACK');raise
            if not cursor:
                self.repositories.audit('repository.index.delta.completed',job['id'])
                return {'state':'succeeded','pages':job['pages'],'source_content_read':False,'incremental':True}
        self.db.execute("UPDATE repository_index_jobs SET state='queued',lease_token=NULL,lease_until=NULL,updated_at=? WHERE id=? AND lease_token=?",(timestamp(),job['id'],token))
        return {'state':'queued','pages':job['pages'],'source_content_read':False,'incremental':True}
