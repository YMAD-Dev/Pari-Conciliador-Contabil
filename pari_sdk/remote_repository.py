"""Adaptadores de repositório remoto via broker nativo, sem tokens no Python."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re

from .contracts import ConnectorError, DeliveryReceipt, HealthStatus, RepositoryPage, RepositoryResource
from .filesystem import DirectoryPage, MAX_DOCUMENT_BYTES
from .validation import require_permission


class NativeDocumentRepository:
    def __init__(self,repository_id,transport,incoming:Path):
        self.id,self.transport,self.incoming=repository_id,transport,incoming

    def _authorize(self,context,permission):
        require_permission(context,permission)
        if context.instance_id!=self.id or context.organization_id!='local-workspace':
            raise ConnectorError(code='REPOSITORY_INSTANCE_MISMATCH')
        if self.transport is None:raise ConnectorError(code='CLOUD_NATIVE_HOST_REQUIRED')

    def _call(self,payload):
        return self.transport.repository_call({'id':self.id,**payload})

    def health(self,context):
        self._authorize(context,'documents.browse')
        self.list_directory(context)
        return HealthStatus(status='available',code='CLOUD_FOLDER_AVAILABLE')

    test_connection=health

    def list_directory(self,context,*,folder_id='',cursor=None):
        self._authorize(context,'documents.browse')
        result=self._call({'verb':'browse','folder_id':folder_id,'cursor':cursor})
        page=RepositoryPage(resources=tuple(RepositoryResource(**r) for r in result['resources']),next_cursor=result.get('next_cursor'))
        return DirectoryPage(tuple(result['folders']),page,result['folder_id'],result['parent_id'])

    def browse(self,context,*,folder_id,cursor):
        return self.list_directory(context,folder_id=folder_id or '',cursor=cursor).resources

    def changes(self,context,*,cursor=None):
        self._authorize(context,'documents.browse')
        return self._call({'verb':'delta','cursor':cursor})

    def download(self,context,resource_id,*,expected_etag):
        self._authorize(context,'documents.read')
        result=self._call({'verb':'download','resource_id':resource_id,'source_version':expected_etag})
        identifier=result.get('file_id')
        if not isinstance(identifier,str) or re.fullmatch(r'[a-f0-9-]{36}',identifier) is None:
            raise ConnectorError(code='CLOUD_HANDOFF_INVALID')
        candidate=self.incoming/(identifier+'.blob')
        try:
            info=candidate.lstat()
            if candidate.is_symlink() or (hasattr(candidate,'is_junction') and candidate.is_junction()) or info.st_size>MAX_DOCUMENT_BYTES:
                raise ConnectorError(code='CLOUD_HANDOFF_INVALID')
            with candidate.open('rb') as stream:content=stream.read(MAX_DOCUMENT_BYTES+1)
            if (len(content)>MAX_DOCUMENT_BYTES or len(content)!=result.get('size') or hashlib.sha256(content).hexdigest()!=result.get('sha256')
                or result.get('source_version')!=expected_etag):
                raise ConnectorError(code='CLOUD_HANDOFF_INVALID')
            return content
        finally:
            candidate.unlink(missing_ok=True)


class NativeOutputRepository(NativeDocumentRepository):
    def __init__(self,repository_id,transport,incoming,package_reference):
        super().__init__(repository_id,transport,incoming)
        self.package_reference=package_reference

    def health(self,context):
        self._authorize(context,'outputs.verify')
        result=self._call({'verb':'health'})
        return HealthStatus(status=result['status'],code=result['code'])

    def test_connection(self,context):
        return self.health(context)

    def deliver(self,context,*,package_id,idempotency_key,files,expected_version):
        self._authorize(context,'outputs.deliver')
        self._authorize(context,'outputs.verify')
        inventory=[{'path':name,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()} for name,content in sorted(files.items())]
        result=self._call({'verb':'deliver','package_reference':self.package_reference,'idempotency_key':idempotency_key,
                           'inventory':inventory,'expected_version':expected_version})
        receipt=DeliveryReceipt(**result['receipt'])
        if receipt.destination_id!=self.id or not receipt.verified:raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
        return receipt

    def verify_delivery(self,context,receipt):
        self._authorize(context,'outputs.verify')
        result=self._call({'verb':'verify','receipt':asdict(receipt)})
        return result.get('verified') is True
