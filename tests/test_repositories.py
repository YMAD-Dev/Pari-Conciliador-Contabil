from dataclasses import replace
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pari_sdk.contracts import ConnectorContext, ConnectorError
from pari_sdk.filesystem import FilesystemDocumentRepository
from pari_core.repositories import RepositoryService


class FilesystemRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)/'source'
        self.root.mkdir()
        self.context=ConnectorContext(organization_id='org-test',instance_id='repo-test',company_ids=frozenset(),
            granted_permissions=frozenset({'documents.browse','documents.read'}))
        self.provider=FilesystemDocumentRepository(self.root,organization_id='org-test',repository_id='repo-test',instance_id='repo-test',page_size=2)

    def test_browse_unicode_folders_and_read_with_version(self):
        (self.root/'Exercício').mkdir()
        (self.root/'Exercício'/'balancete.txt').write_text('documento de teste',encoding='utf-8')
        page=self.provider.list_directory(self.context)
        self.assertEqual(page.folders[0]['id'],'Exercício')
        resource=self.provider.browse(self.context,folder_id='Exercício',cursor=None).resources[0]
        self.assertEqual(self.provider.download(self.context,resource.resource_id,expected_etag=resource.etag),b'documento de teste')

    def test_scope_permissions_and_unsafe_paths_precede_read(self):
        (self.root/'safe.txt').write_text('safe',encoding='utf-8')
        for context in [replace(self.context,organization_id='other'),replace(self.context,instance_id='other'),replace(self.context,granted_permissions=frozenset())]:
            with self.assertRaises(ConnectorError):self.provider.browse(context,folder_id=None,cursor=None)
        for path in ['../outside.txt','/absolute.txt','safe.txt:stream','.env','folder/../safe.txt','folder\\safe.txt','CON.txt']:
            with self.subTest(path=path),self.assertRaises(ConnectorError):
                self.provider.download(self.context,path,expected_etag='a'*64)

    def test_listing_change_and_source_change_do_not_return_stale_content(self):
        for name in ['a.txt','b.txt','c.txt']:(self.root/name).write_text(name,encoding='utf-8')
        first=self.provider.browse(self.context,folder_id=None,cursor=None)
        self.assertIsNotNone(first.next_cursor)
        (self.root/'new.txt').write_text('new',encoding='utf-8')
        with self.assertRaises(ConnectorError) as stale:
            self.provider.browse(self.context,folder_id=None,cursor=first.next_cursor)
        self.assertEqual(stale.exception.code,'REPOSITORY_LISTING_CHANGED')
        resource=first.resources[0]
        (self.root/resource.resource_id).write_text('versão alterada com outro tamanho',encoding='utf-8')
        with self.assertRaises(ConnectorError) as changed:
            self.provider.download(self.context,resource.resource_id,expected_etag=resource.etag)
        self.assertEqual(changed.exception.code,'REPOSITORY_SOURCE_CHANGED')

    def test_secrets_and_executables_are_not_listed(self):
        for name in ['.env','server.pfx','run.exe','data.txt']:(self.root/name).write_text('synthetic',encoding='utf-8')
        (self.root/'.private').mkdir()
        page=self.provider.list_directory(self.context)
        self.assertEqual([r.name for r in page.resources.resources],['data.txt'])
        self.assertFalse(page.folders)

    def test_root_replacement_requires_new_selection(self):
        self.root.rename(self.root.with_name('previous'))
        self.root.mkdir()
        with self.assertRaises(ConnectorError) as changed:self.provider.health(self.context)
        self.assertEqual(changed.exception.code,'REPOSITORY_ROOT_CHANGED')

    def test_hard_link_to_another_location_is_not_read(self):
        external=self.root.parent/'outside.txt';external.write_text('outside selected root',encoding='utf-8')
        os.link(external,self.root/'alias.txt')
        resource=self.provider.browse(self.context,folder_id=None,cursor=None).resources[0]
        with self.assertRaisesRegex(ConnectorError,'REPOSITORY_LINK_BLOCKED'):
            self.provider.download(self.context,resource.resource_id,expected_etag=resource.etag)


class RepositoryQueueTests(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base=Path(self.temporary.name)
        self.root=self.base/'source'
        self.root.mkdir()
        self.db=sqlite3.connect(self.base/'test.sqlite',isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.addCleanup(self.db.close)
        self.active=True
        self.events=[]
        self.service=RepositoryService(self.db,self.base/'private',eligible=lambda i,c:self.active and i=='source-test' and c=='42',audit=lambda *a:self.events.append(a))
        self.repo=self.service.create({'label':'Pasta de teste','root_path':str(self.root)})['id']

    def queued(self,name='report.txt',content='documento sintético'):
        (self.root/name).write_text(content,encoding='utf-8')
        page=self.service.browse({'id':self.repo})
        resource=next(r for r in page['resources'] if r['name']==name)
        return self.service.enqueue({'id':self.repo,'resource_id':resource['resource_id'],'source_version':resource['version'],
                                    'source_instance_id':'source-test','company_code':'42'})

    def test_stages_privately_with_history_and_content_deduplication(self):
        one=self.queued()
        again=self.service.enqueue({'id':self.repo,'resource_id':'report.txt','source_version':self.service.browse({'id':self.repo})['resources'][0]['version'],
                                    'source_instance_id':'source-test','company_code':'42'})
        self.assertEqual(one['id'],again['id'])
        self.assertEqual(self.service.run({'id':one['id']})['state'],'succeeded')
        two=self.queued('copy.txt')
        result=self.service.run({'id':two['id']})
        self.assertEqual(result['identity_state'],'unverified')
        documents=self.service.documents()['documents']
        self.assertEqual(len(documents),1)
        self.assertEqual(documents[0]['source_count'],2)
        self.assertTrue(list((self.base/'private'/'Documents').rglob('*.blob')))
        self.assertEqual((self.root/'report.txt').read_text(encoding='utf-8'),'documento sintético')

    def test_preparation_paginates_real_totals_and_keeps_deduplicated_documents_separate(self):
        for name in ['original.txt','copy.txt']:
            self.service.run({'id':self.queued(name)['id']})
        pending=self.queued('pending.txt')
        base=dict(self.db.execute('SELECT * FROM document_transfer_jobs WHERE id=?',(pending['id'],)).fetchone())
        for i in range(126):
            row={**base,'id':f'page-{i:03}','idempotency_key':f'page-{i:03}','resource_id':f'page-{i:03}.txt',
                 'company_code':'other' if i==125 else '42','state':'blocked' if i==0 else 'queued'}
            self.db.execute('INSERT INTO document_transfer_jobs ('+','.join(row)+') VALUES ('+','.join('?' for _ in row)+')',list(row.values()))
        scope={'source_instance_id':'source-test','company_code':'42','page_size':10}
        first=self.service.preparation(scope)
        self.assertEqual(first['summary'],{'total':128,'pending':126,'succeeded':2,'attention':1,'documents':1})
        self.assertEqual(len(first['jobs']),10)
        self.assertEqual(first['documents'][0]['source_count'],2)
        self.assertEqual(first['documents'][0]['name'],'original.txt')
        second=self.service.preparation({**scope,'queue_offset':10})
        self.assertTrue({j['id'] for j in first['jobs']}.isdisjoint(j['id'] for j in second['jobs']))
        last=self.service.preparation({**scope,'queue_offset':120})
        self.assertEqual(len(last['jobs']),6)
        self.assertEqual(self.service.preparation({**scope,'queue_offset':900})['queue_offset'],120)
        self.assertEqual(self.service.preparation({**scope,'company_code':'other'})['summary']['total'],1)
        self.assertEqual(self.service.preparation({**scope,'company_code':"' OR 1=1 --"})['summary']['total'],0)
        self.assertNotIn('page-124',{j['id'] for j in self.service.jobs()['jobs']})
        self.assertEqual(self.service.jobs({'id':'page-124'})['jobs'][0]['id'],'page-124')
        self.assertEqual(self.service.jobs({'id':"' OR 1=1 --"})['jobs'],[])

    def test_preparation_rejects_invalid_pagination_and_incomplete_scope(self):
        for payload in [{'page_size':True},{'page_size':0},{'page_size':101},{'queue_offset':-1},{'document_offset':1.5},{'queue_offset':True},{'company_code':'42'},{'unknown':1}]:
            with self.subTest(payload=payload),self.assertRaises(ConnectorError):self.service.preparation(payload)

    def test_expired_company_blocks_job_and_can_retry_after_refresh(self):
        job=self.queued()
        self.active=False
        self.assertEqual(self.service.run({'id':job['id']})['error_code'],'CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        self.assertFalse(self.service.documents()['documents'])
        self.active=True
        self.service.retry({'id':job['id']})
        self.assertEqual(self.service.run({'id':job['id']})['state'],'succeeded')

    def test_changed_file_is_blocked_without_creating_a_document(self):
        job=self.queued()
        (self.root/'report.txt').write_text('outra versão de documento',encoding='utf-8')
        result=self.service.run({'id':job['id']})
        self.assertEqual(result['error_code'],'REPOSITORY_SOURCE_CHANGED')
        self.assertFalse(self.service.documents()['documents'])

    def test_activity_expiring_during_read_prevents_prepared_copy(self):
        job=self.queued()
        original=FilesystemDocumentRepository.download
        def expire(provider, *args, **kwargs):
            content=original(provider, *args, **kwargs)
            self.active=False
            return content
        with patch.object(FilesystemDocumentRepository,'download',expire):
            result=self.service.run({'id':job['id']})
        self.assertEqual(result['error_code'],'CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        self.assertFalse(self.service.documents()['documents'])
        self.assertFalse((self.base/'private'/'Documents').exists())

    def test_sensitive_content_is_not_copied_to_document_cache(self):
        job=self.queued(content='{"password":"synthetic-value"}')
        self.assertEqual(self.service.run({'id':job['id']})['error_code'],'REPOSITORY_CREDENTIAL_CONTENT_BLOCKED')
        self.assertFalse((self.base/'private'/'Documents').exists())

    def test_finished_job_cannot_run_twice(self):
        job=self.queued()
        self.service.run({'id':job['id']})
        with self.assertRaises(ConnectorError):self.service.run({'id':job['id']})

    def test_cache_corruption_is_preserved_and_invalidates_prepared_metadata(self):
        first=self.queued()
        self.service.run({'id':first['id']})
        cached=next((self.base/'private'/'Documents').rglob('*.blob'))
        cached.write_bytes(b'tampered cache')
        second=self.queued('second.txt')
        self.assertEqual(self.service.run({'id':second['id']})['error_code'],'REPOSITORY_CACHE_INTEGRITY_FAILED')
        self.assertEqual(cached.read_bytes(),b'tampered cache')
        self.assertEqual(self.service.documents()['documents'][0]['identity_state'],'storage_error')

    def test_reselection_preserves_old_root_record_and_creates_new_authorization(self):
        self.root.rename(self.root.with_name('old-source'))
        self.root.mkdir()
        selected=self.service.create({'label':'Pasta substituída','root_path':str(self.root)})
        self.assertNotEqual(selected['id'],self.repo)
        rows=self.service.list_repositories()['repositories']
        self.assertEqual(len(rows),2)
        self.assertEqual(sum(r['enabled'] for r in rows),1)

    def test_environment_credentials_are_blocked_after_renaming_to_text(self):
        job=self.queued(content='EXAMPLE_CLIENT_SECRET = synthetic-value')
        self.assertEqual(self.service.run({'id':job['id']})['error_code'],'REPOSITORY_CREDENTIAL_CONTENT_BLOCKED')

    def test_internal_storage_and_its_ancestors_cannot_be_document_sources(self):
        private=self.base/'private';private.mkdir(exist_ok=True)
        for folder in [private,self.base]:
            with self.assertRaisesRegex(ConnectorError,'REPOSITORY_PRIVATE_STORAGE_BLOCKED'):
                self.service.create({'label':'Blocked','root_path':str(folder)})


if __name__=='__main__':unittest.main()
