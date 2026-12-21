"""Pacotes revisados, fila explícita de saída e recibos com escopo verificável."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

from pari_sdk.contracts import ConnectorContext, ConnectorError
from pari_sdk.filesystem import FilesystemDocumentRepository, file_version, relative_parts
from pari_sdk.filesystem_output import FilesystemOutputRepository, MAX_FILES, MAX_TOTAL_BYTES
from .packages import MANIFEST_FIELDS, PackageError, SECRET_MARKERS, verify_package, _no_duplicate_json_keys
from .repositories import timestamp


class OutputRepositoryService:
    def __init__(self, repositories):
        self.repositories=repositories
        self.db=repositories.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS output_packages (
            id TEXT PRIMARY KEY,package_id TEXT NOT NULL,company_code TEXT NOT NULL,source_instance_id TEXT NOT NULL,
            fiscal_period TEXT NOT NULL,manifest_sha256 TEXT NOT NULL,stored_path TEXT NOT NULL,
            file_count INTEGER NOT NULL,total_bytes INTEGER NOT NULL,reviewed_at TEXT,created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS output_transfer_jobs (
            id TEXT PRIMARY KEY,idempotency_key TEXT UNIQUE NOT NULL,repository_id TEXT NOT NULL REFERENCES document_repositories(id),
            package_id TEXT NOT NULL REFERENCES output_packages(id),state TEXT NOT NULL,attempts INTEGER NOT NULL,
            error_code TEXT,lease_token TEXT,lease_until TEXT,receipt_json TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
        ''')

    def import_package(self,payload):
        self.repositories._keys(payload,{'root_path','source_instance_id','company_code'})
        self.repositories._company(payload['source_instance_id'],payload['company_code'])
        path=Path(self.repositories._text(payload['root_path'],32760))
        if not path.is_absolute():
            raise ConnectorError(code='REPOSITORY_ABSOLUTE_ROOT_REQUIRED')
        reader=FilesystemDocumentRepository(path,organization_id='local-workspace',repository_id='selected-package',instance_id='selected-package')
        context=ConnectorContext(organization_id='local-workspace',instance_id='selected-package',company_ids=frozenset(),
                                 granted_permissions=frozenset({'documents.read'}))
        with reader._open('manifest.json') as (stream,info):
            if info.st_size>2*1024*1024:raise ConnectorError(code='OUTPUT_INVALID_MANIFEST')
            manifest_bytes=stream.read(2*1024*1024+1)
        preliminary=json.loads(manifest_bytes,object_pairs_hook=_no_duplicate_json_keys)
        if not isinstance(preliminary,dict) or preliminary.get('company_id')!=payload['company_code']:
            raise ConnectorError(code='OUTPUT_PACKAGE_COMPANY_MISMATCH')
        manifest=preliminary
        if set(manifest)!=MANIFEST_FIELDS or not isinstance(manifest.get('files'),list) or not 1<=len(manifest['files'])<MAX_FILES:
            raise ConnectorError(code='OUTPUT_FILE_LIMIT_EXCEEDED')
        content={'manifest.json':manifest_bytes}
        total=len(manifest_bytes)
        for item in manifest['files']:
            if not isinstance(item,dict) or set(item)!={'path','bytes','sha256'} or type(item['bytes']) is not int or item['bytes']<0:
                raise ConnectorError(code='OUTPUT_INVALID_MANIFEST')
            relative_parts(item['path'])
            total+=item['bytes']
            if total>MAX_TOTAL_BYTES:raise ConnectorError(code='OUTPUT_TOTAL_LIMIT_EXCEEDED')
            info=reader._path(item['path']).stat()
            data=reader.download(context,item['path'],expected_etag=file_version(info))
            if hashlib.sha256(data).hexdigest()!=item['sha256']:
                raise ConnectorError(code='OUTPUT_PACKAGE_CHANGED')
            normalized=data.upper()
            if (any(marker.upper() in normalized for marker in SECRET_MARKERS)
                or re.search(rb'(?m)^[A-Z_]{0,64}(?:SECRET|PASSWORD|TOKEN|_PASS)[ \t]*=',normalized)):
                raise ConnectorError(code='REPOSITORY_CREDENTIAL_CONTENT_BLOCKED')
            content[item['path']]=data
        # Bind the private snapshot to the same manifest that was structurally verified.
        with reader._open('manifest.json') as (stream,info):
            if info.st_size!=len(manifest_bytes) or stream.read(len(manifest_bytes)+1)!=manifest_bytes:
                raise ConnectorError(code='OUTPUT_PACKAGE_CHANGED')
        if any(marker.upper() in manifest_bytes.upper() for marker in SECRET_MARKERS):
            raise ConnectorError(code='REPOSITORY_CREDENTIAL_CONTENT_BLOCKED')
        self.repositories._company(payload['source_instance_id'],payload['company_code'])
        identifier=str(uuid4())
        storage=self.repositories.directory/'OutputPackages'/identifier
        storage.mkdir(parents=True,exist_ok=False)
        for name,data in content.items():
            target=storage.joinpath(*relative_parts(name))
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:stream.write(data)
        verify_package(storage)
        digest=hashlib.sha256(manifest_bytes).hexdigest()
        self.db.execute('INSERT INTO output_packages VALUES(?,?,?,?,?,?,?,?,?,NULL,?)',
            (identifier,manifest['package_id'],payload['company_code'],payload['source_instance_id'],manifest['fiscal_period'],
             digest,str(storage),len(content),total,timestamp()))
        self.repositories.audit('output.package.imported',identifier)
        return {'id':identifier,'review_required':True}

    def packages(self):
        return {'packages':[dict(r) for r in self.db.execute('''SELECT id,package_id,company_code,source_instance_id,fiscal_period,
            manifest_sha256,file_count,total_bytes,reviewed_at,created_at FROM output_packages ORDER BY created_at DESC LIMIT 100''')]}

    def _package(self,identifier):
        row=self.db.execute('SELECT * FROM output_packages WHERE id=?',(identifier,)).fetchone()
        if not row:raise ConnectorError(code='OUTPUT_PACKAGE_NOT_FOUND')
        return dict(row)

    def review(self,payload):
        self.repositories._keys(payload,{'id','confirmed'})
        if payload['confirmed'] is not True:raise ConnectorError(code='OUTPUT_REVIEW_REQUIRED')
        package=self._package(payload['id'])
        self.repositories._company(package['source_instance_id'],package['company_code'])
        self._content(package)
        self.db.execute('UPDATE output_packages SET reviewed_at=? WHERE id=?',(timestamp(),package['id']))
        self.repositories.audit('output.package.reviewed',package['id'])
        return {'reviewed':True}

    def _content(self,package):
        path=Path(package['stored_path'])
        manifest=verify_package(path)
        raw=(path/'manifest.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=package['manifest_sha256'] or manifest['company_id']!=package['company_code']:
            raise ConnectorError(code='OUTPUT_PACKAGE_CHANGED')
        result={'manifest.json':raw}
        for item in manifest['files']:
            data=(path/item['path']).read_bytes()
            if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ConnectorError(code='OUTPUT_PACKAGE_CHANGED')
            result[item['path']]=data
        if len(result)>MAX_FILES or sum(map(len,result.values()))>MAX_TOTAL_BYTES:
            raise ConnectorError(code='OUTPUT_TOTAL_LIMIT_EXCEEDED')
        return result

    def _destination(self,identifier):
        row=self.repositories._row(identifier)
        if row['access_mode'] not in {'output','both'}:
            raise ConnectorError(code='OUTPUT_DESTINATION_NOT_AUTHORIZED')
        return row

    def enqueue(self,payload):
        self.repositories._keys(payload,{'repository_id','package_id'})
        destination=self._destination(payload['repository_id'])
        package=self._package(payload['package_id'])
        if not package['reviewed_at']:raise ConnectorError(code='OUTPUT_REVIEW_REQUIRED')
        self.repositories._company(package['source_instance_id'],package['company_code'])
        self._content(package)
        key=hashlib.sha256(json.dumps([destination['id'],package['id'],package['manifest_sha256']]).encode()).hexdigest()
        identifier=str(uuid4());now=timestamp()
        inserted=self.db.execute('''INSERT OR IGNORE INTO output_transfer_jobs
            (id,idempotency_key,repository_id,package_id,state,attempts,created_at,updated_at) VALUES(?,?,?,?,'queued',0,?,?)''',
            (identifier,key,destination['id'],package['id'],now,now)).rowcount
        row=self.db.execute('SELECT id,state FROM output_transfer_jobs WHERE idempotency_key=?',(key,)).fetchone()
        if inserted:self.repositories.audit('output.delivery.queued',row['id'])
        return {**dict(row),'already_queued':not bool(inserted)}

    def jobs(self):
        rows=self.db.execute('''SELECT j.id,j.repository_id,j.package_id,j.state,j.attempts,j.error_code,j.lease_until,j.receipt_json,
            p.company_code,p.fiscal_period,r.label AS repository_label,r.provider FROM output_transfer_jobs j
            JOIN output_packages p ON p.id=j.package_id JOIN document_repositories r ON r.id=j.repository_id
            ORDER BY j.created_at DESC LIMIT 100''')
        return {'jobs':[{k:v for k,v in dict(row).items() if k!='receipt_json'}|{'receipt':json.loads(row['receipt_json']) if row['receipt_json'] else None} for row in rows]}

    def retry(self,payload):
        self.repositories._keys(payload,{'id'})
        row=self.db.execute('SELECT * FROM output_transfer_jobs WHERE id=?',(payload['id'],)).fetchone()
        if not row or row['error_code'] in {'OUTPUT_PACKAGE_CHANGED','REPOSITORY_ROOT_CHANGED','OUTPUT_DESTINATION_CONFLICT'}:
            raise ConnectorError(code='OUTPUT_JOB_CANNOT_RETRY')
        self._destination(row['repository_id'])
        package=self._package(row['package_id'])
        self.repositories._company(package['source_instance_id'],package['company_code'])
        changed=self.db.execute('''UPDATE output_transfer_jobs SET state='queued',error_code=NULL,lease_token=NULL,lease_until=NULL,updated_at=?
            WHERE id=? AND attempts<3 AND (state IN ('failed','blocked') OR (state='running' AND lease_until<?))''',
            (timestamp(),row['id'],timestamp())).rowcount
        if not changed:raise ConnectorError(code='OUTPUT_JOB_CANNOT_RETRY')
        return {'queued':True}

    def run(self,payload):
        self.repositories._keys(payload,{'id'})
        identifier=payload['id'];token=str(uuid4());now=timestamp()
        until=(datetime.now(timezone.utc)+timedelta(seconds=660)).isoformat()
        changed=self.db.execute("""UPDATE output_transfer_jobs SET state='running',attempts=attempts+1,lease_token=?,lease_until=?,updated_at=?
            WHERE id=? AND state='queued' AND attempts<3""",(token,until,now,identifier)).rowcount
        if not changed:raise ConnectorError(code='OUTPUT_JOB_NOT_QUEUED')
        job=dict(self.db.execute('SELECT * FROM output_transfer_jobs WHERE id=?',(identifier,)).fetchone())
        try:
            package=self._package(job['package_id'])
            if not package['reviewed_at']:raise ConnectorError(code='OUTPUT_REVIEW_REQUIRED')
            self.repositories._company(package['source_instance_id'],package['company_code'])
            destination=self._destination(job['repository_id'])
            files=self._content(package)
            if destination['provider']=='microsoft365':
                from pari_sdk.remote_repository import NativeOutputRepository
                provider=NativeOutputRepository(destination['id'],self.repositories.transport,self.repositories.directory/'CloudIncoming',package['id'])
            else:
                provider=FilesystemOutputRepository(Path(destination['root_path']),organization_id='local-workspace',repository_id=destination['id'],
                    instance_id=destination['id'],root_identity=(int(destination['root_device']),int(destination['root_inode'])))
            context=ConnectorContext(organization_id='local-workspace',instance_id=destination['id'],company_ids=frozenset({package['company_code']}),
                granted_permissions=frozenset({'outputs.deliver','outputs.verify'}))
            self.repositories._company(package['source_instance_id'],package['company_code'])
            owned=self.db.execute("SELECT 1 FROM output_transfer_jobs WHERE id=? AND lease_token=? AND state='running' AND lease_until>?",(identifier,token,timestamp())).fetchone()
            if not owned:raise ConnectorError(code='OUTPUT_JOB_LEASE_EXPIRED')
            receipt=provider.deliver(context,package_id='package-'+package['id'],idempotency_key=job['idempotency_key'],files=files,expected_version=None)
            record={**asdict(receipt),'verification_scope':'remote-graph' if destination['provider']=='microsoft365' else 'local-filesystem','cloud_sync':
                'confirmed' if destination['provider']=='microsoft365' else 'unconfirmed' if destination['provider'].endswith('-desktop') else 'not-applicable'}
            self.db.execute("""UPDATE output_transfer_jobs SET state='succeeded',receipt_json=?,error_code=NULL,updated_at=?
                WHERE id=? AND lease_token=? AND state='running'""",(json.dumps(record),timestamp(),identifier,token))
            self.repositories.audit('output.delivery.verified',identifier)
            return {'state':'succeeded','receipt':record}
        except Exception as error:
            code=error.code if isinstance(error,ConnectorError) else 'OUTPUT_INVALID_PACKAGE' if isinstance(error,PackageError) else 'OUTPUT_DELIVERY_FAILED'
            state='blocked' if code in {'CURRENT_COMPANY_ELIGIBILITY_REQUIRED','REPOSITORY_ROOT_CHANGED','OUTPUT_PACKAGE_CHANGED','OUTPUT_DESTINATION_CONFLICT'} else 'failed'
            self.db.execute("""UPDATE output_transfer_jobs SET state=?,error_code=?,attempts=attempts-?,updated_at=?
                WHERE id=? AND lease_token=? AND state='running'""",(state,code,int(code=='CURRENT_COMPANY_ELIGIBILITY_REQUIRED'),timestamp(),identifier,token))
            self.repositories.audit('output.delivery.failed',identifier,code)
            return {'state':state,'error_code':code}
