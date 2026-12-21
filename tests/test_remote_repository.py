from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pari_core.studio_bridge import StdioAuthorizedJsonTransport
from pari_sdk.contracts import ConnectorContext,ConnectorError
from pari_sdk.remote_repository import NativeDocumentRepository,NativeOutputRepository


class NativeRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.incoming=Path(self.temporary.name)
        self.calls=[];self.response={}
        class Transport:
            def repository_call(inner,payload):self.calls.append(payload);return self.response
        self.transport=Transport()
        self.context=ConnectorContext(organization_id='local-workspace',instance_id='cloud-test',company_ids=frozenset(),
            granted_permissions=frozenset({'documents.browse','documents.read','outputs.deliver','outputs.verify'}))
        self.adapter=NativeDocumentRepository('cloud-test',self.transport,self.incoming)

    def test_binary_handoff_is_verified_and_removed_without_content_in_rpc(self):
        identifier='10000000-0000-4000-8000-000000000001'
        content=b'synthetic bytes';target=self.incoming/(identifier+'.blob');target.write_bytes(content)
        self.response={'file_id':identifier,'size':len(content),'sha256':hashlib.sha256(content).hexdigest(),'source_version':'a'*64}
        self.assertEqual(self.adapter.download(self.context,'remote-file',expected_etag='a'*64),content)
        self.assertFalse(target.exists())
        self.assertNotIn('synthetic bytes',json.dumps(self.calls))

    def test_tampered_handoff_is_not_returned(self):
        identifier='10000000-0000-4000-8000-000000000001';target=self.incoming/(identifier+'.blob');target.write_bytes(b'tampered')
        self.response={'file_id':identifier,'size':8,'sha256':'a'*64,'source_version':'b'*64}
        with self.assertRaisesRegex(ConnectorError,'CLOUD_HANDOFF_INVALID'):
            self.adapter.download(self.context,'remote-file',expected_etag='b'*64)
        self.assertFalse(target.exists())

    def test_instance_permission_and_path_escape_fail_before_read(self):
        for context in [replace(self.context,instance_id='other'),replace(self.context,granted_permissions=frozenset())]:
            with self.assertRaises(ConnectorError):self.adapter.download(context,'remote-file',expected_etag='a'*64)
        self.assertFalse(self.calls)
        self.response={'file_id':'../outside'}
        with self.assertRaisesRegex(ConnectorError,'CLOUD_HANDOFF_INVALID'):
            self.adapter.download(self.context,'remote-file',expected_etag='a'*64)

    def test_output_sends_inventory_only_and_requires_verified_matching_receipt(self):
        output=NativeOutputRepository('cloud-test',self.transport,self.incoming,'package-ref')
        self.response={'receipt':{'destination_id':'cloud-test','resource_id':'remote-folder','version':'a'*64,'sha256':'a'*64,'verified':True}}
        receipt=output.deliver(self.context,package_id='package',idempotency_key='key',files={'report.txt':b'synthetic report'},expected_version=None)
        self.assertTrue(receipt.verified);self.assertNotIn('synthetic report',json.dumps(self.calls))
        self.assertEqual(self.calls[0]['inventory'][0]['bytes'],16)

    def test_stdio_cloud_exchange_validates_response_and_hides_credentials(self):
        incoming=io.BytesIO(json.dumps({'type':'host_response','request_id':1,'ok':True,'data':{'folders':[]}}).encode()+b'\n')
        outgoing=io.BytesIO();transport=StdioAuthorizedJsonTransport(stdin=incoming,stdout=outgoing)
        result=transport.repository_call({'id':'cloud-test','verb':'browse','folder_id':'','cursor':None})
        self.assertEqual(result,{'folders':[]});request=json.loads(outgoing.getvalue())
        self.assertEqual(request['operation'],'microsoft365.repository')
        self.assertNotIn('credential',json.dumps(request).lower())

    def test_output_health_uses_output_permission_without_document_browsing(self):
        output=NativeOutputRepository('cloud-test',self.transport,self.incoming,'package-ref')
        self.response={'status':'available','code':'CLOUD_FOLDER_AVAILABLE'}
        context=replace(self.context,granted_permissions=frozenset({'outputs.verify'}))
        self.assertEqual(output.test_connection(context).status,'available')
        self.assertEqual(self.calls[-1]['verb'],'health')


if __name__=='__main__':unittest.main()
