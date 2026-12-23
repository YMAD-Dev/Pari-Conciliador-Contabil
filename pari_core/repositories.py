"""Configuração privada de pastas e fila explícita de preparação de documentos."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
from uuid import uuid4

from pari_sdk.contracts import ConnectorContext, ConnectorError
from pari_sdk.filesystem import FilesystemDocumentRepository, relative_parts, is_link
from .packages import SECRET_MARKERS


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class RepositoryService:
    def __init__(self, db: sqlite3.Connection, directory: Path, *, eligible, audit, transport=None):
        self.db,self.directory,self.eligible,self.audit=db,directory,eligible,audit
        self.transport=transport
        db.executescript('''
          CREATE TABLE IF NOT EXISTS document_repositories (
            id TEXT PRIMARY KEY,label TEXT NOT NULL,kind TEXT NOT NULL,root_path TEXT NOT NULL,
            root_device TEXT NOT NULL,root_inode TEXT NOT NULL,enabled INTEGER NOT NULL,created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS document_repository_services(repository_id TEXT PRIMARY KEY REFERENCES document_repositories(id),service TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS document_transfer_jobs (
            id TEXT PRIMARY KEY,idempotency_key TEXT UNIQUE NOT NULL,repository_id TEXT NOT NULL REFERENCES document_repositories(id),
            resource_id TEXT NOT NULL,source_version TEXT NOT NULL,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,
            state TEXT NOT NULL,attempts INTEGER NOT NULL,error_code TEXT,lease_token TEXT,lease_until TEXT,
            document_id TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS staged_documents (
            id TEXT PRIMARY KEY,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,
            sha256 TEXT NOT NULL,size INTEGER NOT NULL,stored_path TEXT NOT NULL,identity_state TEXT NOT NULL,created_at TEXT NOT NULL,
            UNIQUE(source_instance_id,company_code,sha256)
          );
          CREATE TABLE IF NOT EXISTS staged_document_sources (
            id TEXT PRIMARY KEY,document_id TEXT NOT NULL REFERENCES staged_documents(id),
            repository_id TEXT NOT NULL REFERENCES document_repositories(id),resource_id TEXT NOT NULL,
            source_version TEXT NOT NULL,created_at TEXT NOT NULL,
            UNIQUE(document_id,repository_id,resource_id,source_version)
          );
        ''')
        columns={row[1] for row in db.execute('PRAGMA table_info(document_repositories)')}
        if 'provider' not in columns:
            db.execute("ALTER TABLE document_repositories ADD COLUMN provider TEXT NOT NULL DEFAULT 'filesystem'")
        if 'access_mode' not in columns:
            db.execute("ALTER TABLE document_repositories ADD COLUMN access_mode TEXT NOT NULL DEFAULT 'input'")

    @staticmethod
    def _keys(payload, required, optional=frozenset()):
        if not isinstance(payload,dict) or not required<=set(payload) or set(payload)-required-optional:
            raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')

    @staticmethod
    def _text(value, maximum=80):
        if not isinstance(value,str) or not 1<=len(value.strip())<=maximum or any(ord(c)<32 for c in value):
            raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        return value.strip()

    def _row(self, repository_id):
        self._text(repository_id)
        row=self.db.execute('SELECT * FROM document_repositories WHERE id=?',(repository_id,)).fetchone()
        if not row or not row['enabled']:
            raise ConnectorError(code='REPOSITORY_NOT_AVAILABLE')
        return dict(row)

    def _adapter(self, repository_id):
        row=self._row(repository_id)
        if row['access_mode'] not in {'input','both'}:
            raise ConnectorError(code='REPOSITORY_INPUT_NOT_AUTHORIZED')
        if row['provider']=='microsoft365':
            from pari_sdk.remote_repository import NativeDocumentRepository
            provider=NativeDocumentRepository(row['id'],self.transport,self.directory/'CloudIncoming')
            context=ConnectorContext(organization_id='local-workspace',instance_id=row['id'],company_ids=frozenset(),granted_permissions=frozenset({'documents.browse','documents.read'}))
            return provider,context
        identity=(int(row['root_device']),int(row['root_inode']))
        root=Path(row['root_path'])
        if row['provider']=='google-drive-desktop':
            # DriveFS inode numbers are session-local. The approved canonical
            # path and mounted volume remain the persistent authorization;
            # each adapter still pins the current object for its whole I/O.
            try:
                canonical=root.resolve(strict=True);info=canonical.lstat()
            except OSError:raise ConnectorError(code='REPOSITORY_UNAVAILABLE',retryable=True) from None
            if os.path.normcase(str(canonical))!=os.path.normcase(row['root_path']) or is_link(info) or info.st_dev!=identity[0]:
                raise ConnectorError(code='REPOSITORY_ROOT_CHANGED')
            identity=(info.st_dev,info.st_ino)
        provider=FilesystemDocumentRepository(root,organization_id='local-workspace',
            repository_id=row['id'],instance_id=row['id'],root_identity=identity)
        if row['provider']=='google-drive-desktop' and str(identity[1])!=row['root_inode']:
            changed=self.db.execute('UPDATE document_repositories SET root_inode=? WHERE id=? AND root_inode=? AND root_device=? AND enabled=1',
                (str(identity[1]),row['id'],row['root_inode'],row['root_device'])).rowcount
            if changed:self.audit('repository.virtual-root.refreshed',row['id'])
        context=ConnectorContext(organization_id='local-workspace',instance_id=row['id'],company_ids=frozenset(),
                                 granted_permissions=frozenset({'documents.browse','documents.read'}))
        return provider,context

    def list_repositories(self):
        return {'repositories':[{**dict(r),'enabled':bool(r['enabled'])} for r in self.db.execute('SELECT id,label,kind,root_path,enabled,created_at,provider,access_mode FROM document_repositories ORDER BY created_at,id')]}

    def create(self, payload):
        self._keys(payload,{'label','root_path'},{'provider','access_mode'})
        label=self._text(payload['label'])
        root=Path(self._text(payload['root_path'],32760))
        if not root.is_absolute():
            raise ConnectorError(code='REPOSITORY_ABSOLUTE_ROOT_REQUIRED')
        repository_id=str(uuid4())
        provider=FilesystemDocumentRepository(root,organization_id='local-workspace',repository_id=repository_id,instance_id=repository_id)
        actual=str(provider.root)
        private=self.directory.resolve()
        if provider.root.is_relative_to(private) or private.is_relative_to(provider.root):
            raise ConnectorError(code='REPOSITORY_PRIVATE_STORAGE_BLOCKED')
        kind='smb' if os.name=='nt' and actual.startswith('\\\\') else 'filesystem'
        provider_kind=payload.get('provider',kind)
        access_mode=payload.get('access_mode','input')
        if provider_kind not in {'filesystem','smb','google-drive-desktop','onedrive-desktop','sharepoint-desktop'} or access_mode not in {'input','output','both'}:
            raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            existing=next((r for r in self.db.execute('SELECT id,root_path,root_device,root_inode,provider,access_mode FROM document_repositories WHERE enabled=1')
                           if os.path.normcase(r['root_path'])==os.path.normcase(actual)),None)
            if (existing and (existing['root_device'],existing['root_inode'])==tuple(str(v) for v in provider.identity)
                and existing['provider']==provider_kind and existing['access_mode']==access_mode):
                self.db.execute('COMMIT')
                return {'id':existing['id'],'already_configured':True}
            if existing:
                self.db.execute('UPDATE document_repositories SET enabled=0 WHERE id=?',(existing['id'],))
                self.audit('repository.root.reselected',existing['id'])
            self.db.execute('''INSERT INTO document_repositories
                (id,label,kind,root_path,root_device,root_inode,enabled,created_at,provider,access_mode) VALUES(?,?,?,?,?,?,1,?,?,?)''',
                            (repository_id,label,kind,actual,str(provider.identity[0]),str(provider.identity[1]),timestamp(),provider_kind,access_mode))
            self.audit('repository.created',repository_id)
            self.db.execute('COMMIT')
            return {'id':repository_id,'kind':kind,'already_configured':False}
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def register_cloud(self,payload):
        self._keys(payload,{'id','label','provider','access_mode'},{'service'})
        from uuid import UUID
        UUID(payload['id'])
        label=self._text(payload['label'])
        if payload['provider']!='microsoft365' or payload['access_mode'] not in {'input','output','both'}:
            raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        if payload.get('service') not in {None,'onedrive','sharepoint'}:raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        self.db.execute('''INSERT OR IGNORE INTO document_repositories
            (id,label,kind,root_path,root_device,root_inode,enabled,created_at,provider,access_mode)
            VALUES(?,?,'cloud','Microsoft 365','0','0',1,?,'microsoft365',?)''',(payload['id'],label,timestamp(),payload['access_mode']))
        if payload.get('service'):self.db.execute('INSERT OR REPLACE INTO document_repository_services VALUES(?,?)',(payload['id'],payload['service']))
        self.audit('repository.cloud.registered',payload['id'])
        return {'id':payload['id']}

    def browse(self, payload):
        self._keys(payload,{'id'},{'folder_id','cursor'})
        provider,context=self._adapter(payload['id'])
        page=provider.list_directory(context,folder_id=payload.get('folder_id',''),cursor=payload.get('cursor'))
        return {'folders':list(page.folders),'resources':[asdict(r) for r in page.resources.resources],
                'folder_id':page.folder_id,'parent_id':page.parent_id,'next_cursor':page.resources.next_cursor,
                'listing_version':page.resources.delta_cursor,'source_content_read':False}

    def _company(self, instance_id, company_code):
        self._text(instance_id,128)
        self._text(company_code,200)
        if self.eligible(instance_id,company_code) is not True:
            raise ConnectorError(code='CURRENT_COMPANY_ELIGIBILITY_REQUIRED')

    def enqueue(self, payload):
        self._keys(payload,{'id','resource_id','source_version','source_instance_id','company_code'})
        self._row(payload['id'])
        if self._row(payload['id'])['provider']=='microsoft365':self._text(payload['resource_id'],1024)
        else:relative_parts(payload['resource_id'])
        version=payload['source_version']
        if not isinstance(version,str) or re.fullmatch(r'[a-f0-9]{64}',version) is None:
            raise ConnectorError(code='REPOSITORY_SOURCE_VERSION_REQUIRED')
        self._company(payload['source_instance_id'],payload['company_code'])
        key=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        previous=self.db.execute('SELECT id,state FROM document_transfer_jobs WHERE idempotency_key=?',(key,)).fetchone()
        if previous:
            return {'id':previous['id'],'state':previous['state'],'already_queued':True}
        job_id=str(uuid4())
        now=timestamp()
        inserted=self.db.execute('''INSERT OR IGNORE INTO document_transfer_jobs
          (id,idempotency_key,repository_id,resource_id,source_version,source_instance_id,company_code,state,attempts,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,'queued',0,?,?)''',(job_id,key,payload['id'],payload['resource_id'],version,payload['source_instance_id'],payload['company_code'],now,now)).rowcount
        if not inserted:
            previous=self.db.execute('SELECT id,state FROM document_transfer_jobs WHERE idempotency_key=?',(key,)).fetchone()
            return {'id':previous['id'],'state':previous['state'],'already_queued':True}
        self.audit('repository.document.queued',job_id)
        return {'id':job_id,'state':'queued','already_queued':False}

    def jobs(self, payload=None):
        payload={} if payload is None else payload
        self._keys(payload,set(),{'id'})
        parameters=[self._text(payload['id'],128)] if 'id' in payload else []
        rows=self.db.execute('''SELECT j.id,j.repository_id,j.resource_id,j.source_instance_id,j.company_code,j.state,j.attempts,
            j.error_code,j.document_id,j.updated_at,j.lease_until,r.label AS repository_label FROM document_transfer_jobs j
            JOIN document_repositories r ON r.id=j.repository_id'''+(' WHERE j.id=?' if parameters else '')+
            ' ORDER BY j.created_at DESC,j.id LIMIT 100',parameters)
        return {'jobs':[dict(row) for row in rows]}

    def documents(self):
        return {'documents':[dict(r) for r in self.db.execute('''SELECT id,source_instance_id,company_code,sha256,size,identity_state,created_at,
            (SELECT COUNT(*) FROM staged_document_sources s WHERE s.document_id=d.id) AS source_count
            FROM staged_documents d ORDER BY created_at DESC,id LIMIT 100''')]}

    def preparation(self, payload):
        self._keys(payload, set(), {'source_instance_id','company_code','queue_offset','document_offset','page_size'})
        size=payload.get('page_size',10)
        offsets=[payload.get('queue_offset',0),payload.get('document_offset',0)]
        if type(size) is not int or not 1<=size<=100 or any(type(v) is not int or not 0<=v<=10_000_000 for v in offsets):
            raise ConnectorError(code='INVALID_REPOSITORY_REQUEST')
        scoped='source_instance_id' in payload or 'company_code' in payload
        parameters=[]
        if scoped:
            parameters=[self._text(payload.get('source_instance_id'),128),self._text(payload.get('company_code'),128)]
        where=' WHERE source_instance_id=? AND company_code=?' if scoped else ''
        counts={r['state']:r['amount'] for r in self.db.execute('SELECT state,COUNT(*) AS amount FROM document_transfer_jobs'+where+' GROUP BY state',parameters)}
        total=sum(counts.values());succeeded=counts.get('succeeded',0);pending=total-succeeded
        doc_total=self.db.execute('SELECT COUNT(*) FROM staged_documents'+where,parameters).fetchone()[0]
        queue_offset=min(offsets[0],max(0,(pending-1)//size*size))
        document_offset=min(offsets[1],max(0,(doc_total-1)//size*size))
        job_scope=' AND j.source_instance_id=? AND j.company_code=?' if scoped else ''
        jobs=[dict(r) for r in self.db.execute('''SELECT j.id,j.repository_id,j.resource_id,j.source_instance_id,j.company_code,j.state,j.attempts,
            j.error_code,j.document_id,j.updated_at,j.lease_until,r.label AS repository_label FROM document_transfer_jobs j
            JOIN document_repositories r ON r.id=j.repository_id WHERE j.state!='succeeded' '''+job_scope+
            ' ORDER BY j.created_at DESC,j.id LIMIT ? OFFSET ?',[*parameters,size,queue_offset])]
        doc_scope=' WHERE d.source_instance_id=? AND d.company_code=?' if scoped else ''
        docs=[dict(r) for r in self.db.execute('''SELECT d.id,d.source_instance_id,d.company_code,d.size,d.identity_state,
            (SELECT COUNT(*) FROM staged_document_sources s WHERE s.document_id=d.id) AS source_count,
            (SELECT s.resource_id FROM staged_document_sources s WHERE s.document_id=d.id ORDER BY s.created_at,s.id LIMIT 1) AS name
            FROM staged_documents d'''+doc_scope+' ORDER BY d.created_at DESC,d.id LIMIT ? OFFSET ?',[*parameters,size,document_offset])]
        return {'summary':{'total':total,'pending':pending,'succeeded':succeeded,'attention':sum(counts.get(s,0) for s in ('failed','blocked','interrupted')),'documents':doc_total},
                'jobs':jobs,'documents':docs,'queue_offset':queue_offset,'document_offset':document_offset,'page_size':size}

    def retry(self,payload):
        self._keys(payload,{'id'})
        job=self.db.execute('SELECT * FROM document_transfer_jobs WHERE id=?',(payload['id'],)).fetchone()
        if not job or job['error_code'] in {'REPOSITORY_SOURCE_CHANGED','REPOSITORY_ROOT_CHANGED','REPOSITORY_CREDENTIAL_CONTENT_BLOCKED','REPOSITORY_LINK_BLOCKED'}:
            raise ConnectorError(code='REPOSITORY_JOB_CANNOT_RETRY')
        self._row(job['repository_id'])
        self._company(job['source_instance_id'],job['company_code'])
        now=timestamp()
        changed=self.db.execute('''UPDATE document_transfer_jobs SET state='queued',error_code=NULL,lease_token=NULL,lease_until=NULL,updated_at=?
            WHERE id=? AND attempts<3 AND (state IN ('failed','blocked','interrupted') OR (state='running' AND lease_until<?))''',(now,payload['id'],now)).rowcount
        if not changed:
            raise ConnectorError(code='REPOSITORY_JOB_CANNOT_RETRY')
        self.audit('repository.document.retry',payload['id'])
        return {'queued':True}

    def run(self,payload):
        self._keys(payload,{'id'})
        token=str(uuid4())
        now=timestamp()
        until=(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat()
        changed=self.db.execute('''UPDATE document_transfer_jobs SET state='running',attempts=attempts+1,lease_token=?,lease_until=?,updated_at=?
            WHERE id=? AND state='queued' AND attempts<3''',(token,until,now,payload['id'])).rowcount
        if not changed:
            raise ConnectorError(code='REPOSITORY_JOB_NOT_QUEUED')
        job=dict(self.db.execute('SELECT * FROM document_transfer_jobs WHERE id=?',(payload['id'],)).fetchone())
        try:
            self._company(job['source_instance_id'],job['company_code'])
            provider,context=self._adapter(job['repository_id'])
            content=provider.download(context,job['resource_id'],expected_etag=job['source_version'])
            normalized=content.upper()
            if (any(marker.upper() in normalized for marker in SECRET_MARKERS)
                or b'-----BEGIN OPENSSH PRIVATE KEY' in normalized or b'-----BEGIN ENCRYPTED PRIVATE KEY' in normalized
                or re.search(rb'(?m)^[A-Z_]{0,64}(?:SECRET|PASSWORD|TOKEN|_PASS)[ \t]*=',normalized)):
                raise ConnectorError(code='REPOSITORY_CREDENTIAL_CONTENT_BLOCKED')
            del normalized
            self._company(job['source_instance_id'],job['company_code'])
            digest=hashlib.sha256(content).hexdigest()
            owned=self.db.execute("SELECT 1 FROM document_transfer_jobs WHERE id=? AND state='running' AND lease_token=? AND lease_until>?",(job['id'],token,timestamp())).fetchone()
            if not owned:
                raise ConnectorError(code='REPOSITORY_JOB_LEASE_EXPIRED')
            scope=hashlib.sha256(json.dumps([job['source_instance_id'],job['company_code'],digest]).encode()).hexdigest()
            document_id='document-'+scope[:40]
            storage=self.directory/'Documents'/digest[:2]
            storage.mkdir(parents=True,exist_ok=True)
            destination=storage/(digest+'.blob')
            if destination.exists():
                if destination.stat().st_size!=len(content) or hashlib.sha256(destination.read_bytes()).hexdigest()!=digest:
                    self.db.execute("UPDATE staged_documents SET identity_state='storage_error' WHERE sha256=?",(digest,))
                    raise ConnectorError(code='REPOSITORY_CACHE_INTEGRITY_FAILED')
            else:
                staging=storage/(job['id']+'-'+token+'.partial')
                try:
                    with staging.open('xb') as stream:
                        stream.write(content)
                        stream.flush()
                        os.fsync(stream.fileno())
                    # Hard-link publication never overwrites an existing cache object.
                    try:
                        os.link(staging,destination)
                    except FileExistsError:
                        if hashlib.sha256(destination.read_bytes()).hexdigest()!=digest:
                            self.db.execute("UPDATE staged_documents SET identity_state='storage_error' WHERE sha256=?",(digest,))
                            raise ConnectorError(code='REPOSITORY_CACHE_INTEGRITY_FAILED')
                finally:
                    staging.unlink(missing_ok=True)
            self.db.execute('BEGIN IMMEDIATE')
            try:
                current=self.db.execute('SELECT state,lease_token,lease_until FROM document_transfer_jobs WHERE id=?',(job['id'],)).fetchone()
                if current['state']!='running' or current['lease_token']!=token or current['lease_until']<timestamp():
                    raise ConnectorError(code='REPOSITORY_JOB_LEASE_EXPIRED')
                self.db.execute('INSERT OR IGNORE INTO staged_documents VALUES(?,?,?,?,?,?,?,?)',
                    (document_id,job['source_instance_id'],job['company_code'],digest,len(content),str(destination),'unverified',timestamp()))
                self.db.execute('INSERT OR IGNORE INTO staged_document_sources VALUES(?,?,?,?,?,?)',
                    (str(uuid4()),document_id,job['repository_id'],job['resource_id'],job['source_version'],timestamp()))
                self.db.execute("UPDATE document_transfer_jobs SET state='succeeded',document_id=?,error_code=NULL,updated_at=? WHERE id=?",(document_id,timestamp(),job['id']))
                self.audit('repository.document.staged',job['id'])
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            return {'state':'succeeded','document_id':document_id,'identity_state':'unverified','sha256':digest,'size':len(content)}
        except Exception as error:
            code=error.code if isinstance(error,ConnectorError) else 'REPOSITORY_STORAGE_UNAVAILABLE' if isinstance(error,OSError) else 'REPOSITORY_PREPARATION_FAILED'
            state='blocked' if code in {'CURRENT_COMPANY_ELIGIBILITY_REQUIRED','REPOSITORY_SOURCE_CHANGED','REPOSITORY_ROOT_CHANGED','REPOSITORY_CREDENTIAL_CONTENT_BLOCKED','REPOSITORY_LINK_BLOCKED'} else 'failed'
            self.db.execute('''UPDATE document_transfer_jobs SET state=?,error_code=?,updated_at=? WHERE id=? AND lease_token=? AND state='running' ''',
                (state,code,timestamp(),job['id'],token))
            if code=='CURRENT_COMPANY_ELIGIBILITY_REQUIRED':
                self.db.execute('UPDATE document_transfer_jobs SET attempts=MAX(0,attempts-1) WHERE id=? AND lease_token=?',(job['id'],token))
            self.audit('repository.document.blocked',job['id'],code)
            return {'state':state,'error_code':code}
