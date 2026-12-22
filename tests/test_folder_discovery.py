from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch
from pari_core.local_app import LocalApplication
from pari_core.folder_discovery import similar
from pari_sdk.contracts import ConnectorError
from pari_sdk.filesystem import FilesystemDocumentRepository


class FolderDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.app=LocalApplication(self.base/'Private/Database')
        self.company=lambda source,code:{'tax_id':'04252011000110','name':'HORIZONTE REMOCOES LEVES E PESADAS LTDA','source_instance_id':source,'company_code':code}
        self.app.fiscal_company=self.company;self.app.engine.company=self.company
        self.app.repositories.eligible=lambda *_:True
        self.flow=self.app.workflow
        self.input=self.base/'Input';self.input.mkdir()
        self.repo=self.app.repositories.create({'label':'Fonte sintética','root_path':str(self.input)})
    def tearDown(self):self.app.close();self.temp.cleanup()
    def create(self):return self.flow.create({'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':False})['id']
    def finish(self,identifier):
        for _ in range(150):
            result=self.flow.tick({'id':identifier})
            if result['state'] in {'needs_attention','completed','waiting','cancelled','paused'}:return
        self.fail('Search did not settle')
    def node(self,identifier):return next(n for n in self.flow.snapshot({'id':identifier})['nodes'] if n['kind']=='repository')
    def choose(self,identifier,action,ids=None):
        node=self.node(identifier)
        return self.flow.discovery.decide({'id':identifier,'node_id':node['id'],'search_id':node['discovery']['id'],'action':action,'candidate_ids':ids or []})
    def mappings(self):return self.app.repository_index.mappings({'id':self.repo['id']})['mappings']

    def test_normalizes_accents_legal_suffixes_prefix_numbers_and_similar_spelling(self):
        self.assertTrue(similar('001 - Horizonte Remoções','HORIZONTE REMOCOES LEVES E PESADAS LTDA'))
        self.assertTrue(similar('Horizonte Remocoess','Horizonte Remocoes Ltda'))
        self.assertFalse(similar('Outra empresa Serviços','Horizonte Serviços Ltda'))
        self.assertFalse(similar('Documentos de empresas','Horizonte Serviços Ltda'))

    def test_unique_matching_folder_is_bound_and_collected_automatically(self):
        target=self.input/'001 - Horizonte Remoções';target.mkdir()
        (target/'bank.csv').write_text('company_tax_id;bank_account;external_id;date;amount;reference;description\n04252011000110;bank-1;txn;2025-01-02;-10.00;;Synthetic\n',encoding='utf-8')
        other=self.input/'Outra empresa';other.mkdir();(other/'private.json').write_text('{}')
        identifier=self.create();self.finish(identifier)
        self.assertEqual([r['folder_id'] for r in self.mappings()],[target.name])
        node=self.node(identifier)
        self.assertEqual(node['state'],'succeeded');self.assertEqual(node['progress']['documents'],1)
        self.assertEqual(node['discovery']['state'],'linked')
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM staged_documents').fetchone()[0],1)
        self.assertTrue(json.loads(self.app.db.execute('SELECT details_json FROM repository_folder_decisions').fetchone()[0])['automatic'])

    def test_two_candidates_wait_for_explicit_selection_and_resume(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        identifier=self.create();self.finish(identifier);node=self.node(identifier)
        self.assertEqual(node['discovery']['state'],'choose');self.assertEqual(len(node['discovery']['candidates']),2)
        self.assertFalse(self.mappings())
        selected=node['discovery']['candidates'][0]
        self.choose(identifier,'select',[selected['id']]);self.assertIn(identifier,self.flow.ready({})['ids'])
        self.finish(identifier)
        self.assertEqual([r['folder_id'] for r in self.mappings()],[selected['location']])

    def test_empty_search_requires_confirmation_and_reuses_absence_without_new_reads(self):
        identifier=self.create();self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'not_found')
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM repository_folder_decisions').fetchone()[0],0)
        self.choose(identifier,'absent');self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'absent')
        self.assertEqual(self.node(identifier)['state'],'needs_attention')
        next_run=self.create()
        with patch.object(FilesystemDocumentRepository,'list_directory',side_effect=AssertionError('Saved decision must be reused')):
            self.finish(next_run)
        self.assertEqual(self.node(next_run)['discovery']['state'],'absent')
        self.choose(next_run,'rescan');self.finish(next_run)
        self.assertEqual(self.node(next_run)['discovery']['state'],'not_found')

    def test_document_cnpj_locates_folder_even_without_matching_folder_name(self):
        folder=self.input/'Cadastro 001';folder.mkdir()
        (folder/'cartao-cnpj.txt').write_text('Cadastro sintético CNPJ 04.252.011/0001-10',encoding='utf-8')
        identifier=self.create();self.finish(identifier)
        self.assertEqual([r['folder_id'] for r in self.mappings()],[folder.name])
        self.assertTrue(any('documento' in r for r in self.node(identifier)['discovery']['candidates'][0]['reasons']))

    def test_absence_expiration_restarts_search_in_same_workflow(self):
        identifier=self.create();self.finish(identifier);self.choose(identifier,'absent');self.finish(identifier)
        previous=self.node(identifier)['discovery']['id']
        self.app.db.execute("UPDATE repository_folder_decisions SET valid_until='2000-01-01T00:00:00+00:00'")
        self.assertIn(identifier,self.flow.ready({})['ids']);self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'not_found')
        self.assertNotEqual(self.node(identifier)['discovery']['id'],previous)

    def test_access_error_is_incomplete_and_cannot_be_confirmed_as_absent(self):
        identifier=self.create()
        with patch.object(FilesystemDocumentRepository,'list_directory',side_effect=ConnectorError(code='REPOSITORY_DIRECTORY_UNAVAILABLE')):
            self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'incomplete')
        with self.assertRaises(ValueError):self.choose(identifier,'absent')
        self.assertFalse(self.mappings())

    def test_existing_other_company_binding_is_never_overwritten(self):
        target=self.input/'Horizonte Remoções';target.mkdir()
        self.app.repository_index.map_folder({'id':self.repo['id'],'folder_id':target.name,'source_instance_id':'source','company_code':'99'})
        identifier=self.create();self.finish(identifier);node=self.node(identifier)
        self.assertTrue(node['discovery']['candidates'][0]['conflict'])
        with self.assertRaises(ValueError):self.choose(identifier,'select',[node['discovery']['candidates'][0]['id']])
        self.assertEqual(self.mappings()[0]['company_code'],'99')
        with self.assertRaises(ConnectorError):self.app.repository_index.map_folder({'id':self.repo['id'],'folder_id':target.name,'source_instance_id':'source','company_code':'42'},preserve_other_company=True)

    def test_root_file_match_requires_confirmation_instead_of_collecting_whole_shared_root(self):
        (self.input/'04252011000110-cadastro.txt').write_text('04252011000110')
        identifier=self.create();self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'choose');self.assertFalse(self.mappings())

    def test_decision_cannot_inject_arbitrary_path_or_reuse_stale_search(self):
        (self.input/'Horizonte Remoções Matriz').mkdir();(self.input/'Horizonte Remoções Filial').mkdir()
        identifier=self.create();self.finish(identifier)
        with self.assertRaises(ValueError):self.choose(identifier,'select',['../../outside'])
        node=self.node(identifier)
        with self.assertRaises(ValueError):self.flow.discovery.decide({'id':identifier,'node_id':node['id'],'search_id':'stale','action':'absent','candidate_ids':[]})
        self.assertFalse(self.mappings())

    def test_automatic_mapping_does_not_restart_other_source_checkpoints(self):
        (self.input/'Horizonte Remoções').mkdir()
        class Host:
            def workflow_call(inner,payload):return {'state':'queued','checkpoint':{'pages':payload.get('checkpoint',{}).get('pages',0)+1}} if payload['operation']=='accounting' else {'valid':True}
        self.app.host_transport=Host();identifier=self.create();pages=[]
        for _ in range(24):
            self.flow.tick({'id':identifier})
            accounting=next(n for n in self.flow.nodes(identifier) if n['kind']=='accounting')
            pages.append(json.loads(accounting['checkpoint_json']).get('pages',0))
        self.assertTrue(self.mappings());self.assertEqual(pages,sorted(pages))

    def test_changed_registered_root_is_incomplete_instead_of_searching_forever(self):
        identifier=self.create()
        with patch.object(self.app.repositories,'_adapter',side_effect=ConnectorError(code='REPOSITORY_ROOT_CHANGED')):
            self.finish(identifier)
        value=self.node(identifier)['discovery']
        self.assertEqual(value['state'],'incomplete');self.assertTrue(value['errors'])
        self.assertFalse(self.flow.ready({})['ids'])

    def test_pending_choice_survives_pause_without_mapping_until_resume(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        identifier=self.create();self.finish(identifier);self.flow.action({'id':identifier,'action':'pause'})
        chosen=self.node(identifier)['discovery']['candidates'][0]['id'];self.choose(identifier,'select',[chosen])
        self.assertFalse(self.flow.ready({})['ids']);self.assertFalse(self.mappings())
        self.flow.action({'id':identifier,'action':'resume'});self.finish(identifier);self.assertEqual(len(self.mappings()),1)

    def test_expired_activity_allows_saving_choice_but_does_not_perform_source_read(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        identifier=self.create();self.finish(identifier)
        company=self.company('source','42')
        self.app.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)',('source','42',company['name'],company['tax_id'],'unique_valid_format','2026-01-01T00:00:00+00:00'))
        chosen=self.node(identifier)['discovery']['candidates'][0]['id']
        with patch.object(self.app,'fiscal_company',side_effect=ConnectorError(code='CURRENT_COMPANY_ELIGIBILITY_REQUIRED')):
            self.choose(identifier,'select',[chosen])
        self.assertFalse(self.mappings());self.assertTrue(self.node(identifier)['discovery']['decision_pending'])
        self.finish(identifier);self.assertEqual(len(self.mappings()),1)

    def test_failed_application_does_not_spin_and_preserves_partial_warning(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        identifier=self.create();self.finish(identifier)
        self.choose(identifier,'select',[c['id'] for c in self.node(identifier)['discovery']['candidates']])
        with patch.object(self.app.repository_index,'map_folder',side_effect=ConnectorError(code='REPOSITORY_DIRECTORY_UNAVAILABLE')):
            self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'incomplete')
        self.assertFalse(self.node(identifier)['discovery']['decision_pending']);self.assertFalse(self.flow.ready({})['ids'])


if __name__=='__main__':unittest.main()
