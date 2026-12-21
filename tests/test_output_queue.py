from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from pari_core.output_repositories import OutputRepositoryService
from pari_core.packages import create_package
from pari_core.repositories import RepositoryService
from pari_models.accounting import ValidationResult
from pari_sdk.contracts import ConnectorError


class OutputQueueTests(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.base=Path(self.temporary.name)
        self.db=sqlite3.connect(self.base/'queue.sqlite',isolation_level=None);self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.active=True
        self.repositories=RepositoryService(self.db,self.base/'private',eligible=lambda i,c:self.active and i=='source' and c=='42',audit=lambda *args:None)
        self.outputs=OutputRepositoryService(self.repositories)
        self.destination=self.base/'destination';self.destination.mkdir()
        self.repo=self.repositories.create({'label':'Saída sintética','root_path':str(self.destination),'access_mode':'output','provider':'google-drive-desktop'})['id']
        gates=tuple(ValidationResult(rule_id=name,status='PASS',evidence_ids=('synthetic-evidence',),message='Sintético') for name in ['accounting','coverage','evidence','duplicates'])
        self.package=create_package(self.base/'original',package_id='package-test',reconciliation_id='reconciliation-test',company_id='42',fiscal_period='2025-01',revision=1,
            artifacts={'report.txt':b'Purely synthetic.'},validations=gates)

    def imported(self):
        return self.outputs.import_package({'root_path':str(self.package),'source_instance_id':'source','company_code':'42'})['id']

    def queued(self):
        identifier=self.imported();self.outputs.review({'id':identifier,'confirmed':True})
        return self.outputs.enqueue({'repository_id':self.repo,'package_id':identifier})

    def test_review_required_and_delivery_receipt_does_not_assume_cloud_sync(self):
        identifier=self.imported()
        with self.assertRaisesRegex(ConnectorError,'OUTPUT_REVIEW_REQUIRED'):
            self.outputs.enqueue({'repository_id':self.repo,'package_id':identifier})
        self.outputs.review({'id':identifier,'confirmed':True})
        task=self.outputs.enqueue({'repository_id':self.repo,'package_id':identifier})
        result=self.outputs.run({'id':task['id']})
        self.assertEqual(result['state'],'succeeded')
        self.assertTrue(result['receipt']['verified'])
        self.assertEqual(result['receipt']['cloud_sync'],'unconfirmed')
        self.assertEqual(result['receipt']['verification_scope'],'local-filesystem')
        self.assertEqual(len(list(self.destination.iterdir())),1)
        repeated=self.outputs.enqueue({'repository_id':self.repo,'package_id':identifier})
        self.assertEqual(repeated['id'],task['id'])

    def test_input_only_root_cannot_be_output_and_output_only_cannot_be_browsed(self):
        with self.assertRaisesRegex(ConnectorError,'REPOSITORY_INPUT_NOT_AUTHORIZED'):
            self.repositories.browse({'id':self.repo})
        root=self.base/'readonly';root.mkdir()
        readonly=self.repositories.create({'label':'Originais','root_path':str(root)})['id']
        identifier=self.imported();self.outputs.review({'id':identifier,'confirmed':True})
        with self.assertRaisesRegex(ConnectorError,'OUTPUT_DESTINATION_NOT_AUTHORIZED'):
            self.outputs.enqueue({'repository_id':readonly,'package_id':identifier})
        self.assertEqual(list(root.iterdir()),[])

    def test_expired_activity_blocks_delivery_and_refresh_can_resume(self):
        task=self.queued();self.active=False
        self.assertEqual(self.outputs.run({'id':task['id']})['error_code'],'CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        self.assertEqual(list(self.destination.iterdir()),[])
        self.active=True;self.outputs.retry({'id':task['id']})
        self.assertEqual(self.outputs.run({'id':task['id']})['state'],'succeeded')

    def test_wrong_company_is_rejected_before_import(self):
        self.repositories.eligible=lambda i,c:True
        with self.assertRaisesRegex(ConnectorError,'OUTPUT_PACKAGE_COMPANY_MISMATCH'):
            self.outputs.import_package({'root_path':str(self.package),'source_instance_id':'source','company_code':'43'})
        self.assertEqual(self.outputs.packages()['packages'],[])

    def test_private_snapshot_tampering_blocks_delivery(self):
        task=self.queued()
        cached=next((self.base/'private/OutputPackages').glob('*/report.txt'))
        cached.write_bytes(b'Changed')
        self.assertNotEqual(self.outputs.run({'id':task['id']})['state'],'succeeded')
        self.assertEqual(list(self.destination.iterdir()),[])
        self.assertEqual((self.package/'report.txt').read_bytes(),b'Purely synthetic.')


if __name__=='__main__':unittest.main()
