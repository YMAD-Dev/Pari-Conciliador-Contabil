from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pari_core.repositories import RepositoryService
from pari_core.repository_index import RepositoryIndex
from pari_sdk.contracts import ConnectorError
from pari_sdk.filesystem import FilesystemDocumentRepository


class RepositoryIndexTests(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.base=Path(self.temporary.name);self.root=self.base/'source';self.root.mkdir()
        self.db=sqlite3.connect(self.base/'index.sqlite',isolation_level=None);self.db.row_factory=sqlite3.Row;self.addCleanup(self.db.close)
        self.active=True
        self.repositories=RepositoryService(self.db,self.base/'private',eligible=lambda i,c:self.active,audit=lambda *args:None)
        self.repository=self.repositories.create({'label':'Source','root_path':str(self.root)})['id']
        self.index=RepositoryIndex(self.repositories)

    def scan(self):
        job=self.index.enqueue({'id':self.repository})
        return self.index.run({'id':job['id']})

    def test_recursive_metadata_index_does_not_download_contents(self):
        (self.root/'year').mkdir();(self.root/'a.txt').write_text('synthetic');(self.root/'year/b.txt').write_text('synthetic')
        with patch.object(FilesystemDocumentRepository,'download',side_effect=AssertionError('No content reads')):
            self.assertEqual(self.scan()['state'],'succeeded')
        result=self.index.resources({'id':self.repository})
        self.assertEqual(result['known'],2);self.assertFalse(result['source_content_read'])
        self.assertEqual({r['resource_id'] for r in result['resources']},{'a.txt','year/b.txt'})

    def test_changed_and_missing_sources_preserve_previous_metadata(self):
        (self.root/'a.txt').write_text('one');(self.root/'b.txt').write_text('two');self.scan()
        original={r['resource_id']:r for r in self.index.resources({'id':self.repository})['resources']}
        (self.root/'a.txt').unlink();(self.root/'b.txt').write_text('new version');self.scan()
        result={r['resource_id']:r for r in self.index.resources({'id':self.repository})['resources']}
        self.assertEqual(result['a.txt']['available'],0);self.assertEqual(result['a.txt']['version'],original['a.txt']['version'])
        self.assertNotEqual(result['b.txt']['version'],original['b.txt']['version'])
        self.assertEqual((self.root/'b.txt').read_text(),'new version')

    def test_large_tree_pauses_and_resumes_without_exposing_partial_index(self):
        for number in range(55):
            folder=self.root/str(number);folder.mkdir();(folder/'file.txt').write_text('synthetic')
        job=self.index.enqueue({'id':self.repository})
        self.assertEqual(self.index.run({'id':job['id']})['state'],'queued')
        partial=self.index.resources({'id':self.repository});self.assertEqual(partial['known'],0);self.assertIsNone(partial['available'])
        self.assertEqual(self.index.run({'id':job['id']})['state'],'succeeded')
        self.assertEqual(self.index.resources({'id':self.repository})['known'],55)

    def test_folder_mapping_requires_current_activity_and_preserves_history(self):
        payload={'id':self.repository,'folder_id':'','source_instance_id':'source','company_code':'42'}
        self.active=False
        with self.assertRaisesRegex(ConnectorError,'CURRENT_COMPANY_ELIGIBILITY_REQUIRED'):self.index.map_folder(payload)
        self.active=True;self.index.map_folder(payload);self.index.map_folder({**payload,'company_code':'43'})
        self.assertEqual(len(self.index.mappings({'id':self.repository})['mappings']),1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM repository_folder_mappings').fetchone()[0],2)

    def test_delta_applies_changes_and_deletions_only_to_its_repository(self):
        self.db.execute("UPDATE document_repositories SET provider='microsoft365' WHERE id=?",(self.repository,))
        class Provider:
            def changes(inner,context,*,cursor=None):
                rows=[{'resource_id':'a','parent_id':'root','name':'a.txt','size':2,'version':'a'*64},
                      {'resource_id':'b','parent_id':'root','name':'b.txt','size':3,'version':'b'*64}]
                if cursor is None:return {'supported':True,'resources':rows,'deleted_ids':[],'next_cursor':None,'delta_cursor':'delta-v1'}
                assert cursor=='delta-v1'
                return {'supported':True,'resources':[{**rows[1],'version':'c'*64}],'deleted_ids':['a'],'next_cursor':None,'delta_cursor':'delta-v2'}
        with patch.object(self.repositories,'_adapter',return_value=(Provider(),None)):
            self.assertTrue(self.scan()['incremental']);self.assertTrue(self.scan()['incremental'])
        result={r['resource_id']:r for r in self.index.resources({'id':self.repository})['resources']}
        self.assertEqual(result['a']['available'],0);self.assertEqual(result['b']['version'],'c'*64)

    def test_unsupported_folder_delta_falls_back_to_bounded_metadata_walk(self):
        (self.root/'a.txt').write_text('synthetic')
        provider,context=self.repositories._adapter(self.repository)
        provider.changes=lambda *args,**kwargs:{'supported':False,'reason':'SELECTED_FOLDER_DELTA_UNAVAILABLE'}
        self.db.execute("UPDATE document_repositories SET provider='microsoft365' WHERE id=?",(self.repository,))
        with patch.object(self.repositories,'_adapter',return_value=(provider,context)):
            self.assertEqual(self.scan()['state'],'succeeded')
        self.assertEqual(self.index.resources({'id':self.repository})['known'],1)


if __name__=='__main__':unittest.main()
