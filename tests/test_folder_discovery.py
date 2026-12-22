from legacy_workflow_fixture import create_legacy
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
    def create(self):return create_legacy(self.flow,{'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':False})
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

    def test_manual_folder_choice_is_scoped_validated_and_applied_at_checkpoint(self):
        identifier=self.create();self.finish(identifier);node=self.node(identifier)
        payload={'id':identifier,'node_id':node['id'],'search_id':node['discovery']['id'],'folder_id':'','allow_root':False}
        with self.assertRaises(ValueError):self.flow.discovery.map_selected(payload)
        with self.assertRaises(ConnectorError):self.flow.discovery.map_selected({**payload,'folder_id':'../outside'})
        (self.input/'Escolhida').mkdir()
        self.flow.discovery.map_selected({**payload,'folder_id':'Escolhida'})
        self.assertFalse(self.mappings())
        self.finish(identifier)
        self.assertEqual(self.mappings()[0]['folder_id'],'Escolhida')
        self.assertEqual(self.mappings()[0]['company_code'],'42')

    def test_manual_mapping_never_replaces_another_company_folder(self):
        (self.input/'Outra').mkdir()
        self.app.repository_index.map_folder({'id':self.repo['id'],'folder_id':'Outra','source_instance_id':'source','company_code':'99'})
        identifier=self.create();self.finish(identifier);node=self.node(identifier)
        with self.assertRaises(ConnectorError):self.flow.discovery.map_selected({'id':identifier,'node_id':node['id'],'search_id':node['discovery']['id'],'folder_id':'Outra','allow_root':False})
        self.assertEqual(self.mappings()[0]['company_code'],'99')

    def test_explicit_absence_can_stop_a_healthy_search_before_reading_more_folders(self):
        for i in range(3):(self.input/str(i)).mkdir()
        identifier=self.create()
        for _ in range(15):
            self.flow.tick({'id':identifier})
            if self.node(identifier)['discovery']:break
        self.assertEqual(self.node(identifier)['discovery']['state'],'searching')
        self.choose(identifier,'absent');self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'absent')
        self.assertNotEqual(self.flow.row(identifier)['state'],'completed')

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

    def test_root_match_is_used_without_entering_other_company_trees(self):
        target=self.input/'Horizonte Remoções';target.mkdir()
        (self.input/'Outra empresa'/'Historico'/'2019').mkdir(parents=True)
        original=FilesystemDocumentRepository.list_directory;visited=[]
        def browse(adapter,context,**kwargs):
            visited.append(kwargs.get('folder_id',''))
            if kwargs.get('folder_id','').startswith('Outra empresa'):raise AssertionError('Unrelated company tree must not be scanned')
            return original(adapter,context,**kwargs)
        identifier=self.create()
        with patch.object(FilesystemDocumentRepository,'list_directory',new=browse):self.finish(identifier)
        self.assertEqual(self.node(identifier)['state'],'succeeded')
        self.assertEqual(self.node(identifier)['discovery']['pages'],1)
        self.assertFalse(any(p.startswith('Outra empresa') for p in visited))

    def test_every_root_page_is_checked_before_assuming_a_unique_option(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        original=FilesystemDocumentRepository.list_directory
        def browse(adapter,context,**kwargs):adapter.page_size=1;return original(adapter,context,**kwargs)
        identifier=self.create()
        with patch.object(FilesystemDocumentRepository,'list_directory',new=browse):self.finish(identifier)
        self.assertEqual(len(self.node(identifier)['discovery']['candidates']),2)
        self.assertEqual(self.node(identifier)['discovery']['state'],'choose');self.assertFalse(self.mappings())

    def test_existing_company_directory_prevents_search_inside_known_other_company(self):
        (self.input/'Outra Companhia'/'Documentos'/'2025').mkdir(parents=True)
        self.app.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)',('source','99','OUTRA COMPANHIA LTDA','11222333000181','unique_valid_format','2026-01-01T00:00:00+00:00'))
        identifier=self.create();self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['pages'],1)
        self.assertEqual(self.node(identifier)['discovery']['state'],'not_found')

    def test_collection_uses_requested_years_without_reading_old_year_directories(self):
        target=self.input/'Horizonte Remoções';target.mkdir()
        for year in [2019,2020,2025,2026]:
            folder=target/str(year);folder.mkdir()
            (folder/'bank.csv').write_text(f'company_tax_id;bank_account;external_id;date;amount;reference;description\n04252011000110;bank-1;txn-{year};{year}-01-02;-10.00;;Synthetic\n',encoding='utf-8')
        identifier=create_legacy(self.flow,{'source_instance_id':'source','company_code':'42','years':[2025,2026],'fiscal_authorized':False});self.finish(identifier)
        node=self.node(identifier)
        self.assertEqual((node['progress']['documents'],node['progress']['skipped_year_folders']),(2,2))
        origins=[r[0] for r in self.app.db.execute('SELECT resource_id FROM staged_document_sources')]
        self.assertEqual(len(origins),2);self.assertTrue(all('/2025/' in p or '/2026/' in p for p in origins))

    def test_google_drive_session_inode_is_refreshed_on_same_approved_path_and_volume(self):
        stat=self.input.stat()
        self.app.db.execute("UPDATE document_repositories SET provider='google-drive-desktop',root_inode=? WHERE id=?",(str(stat.st_ino+1),self.repo['id']))
        provider,context=self.app.repositories._adapter(self.repo['id']);provider.list_directory(context,folder_id='',cursor=None)
        row=self.app.repositories._row(self.repo['id'])
        self.assertEqual((row['root_device'],row['root_inode']),(str(stat.st_dev),str(stat.st_ino)))
        self.assertEqual(row['root_path'],str(self.input.resolve()))

    def test_google_drive_volume_change_remains_blocked(self):
        stat=self.input.stat()
        self.app.db.execute("UPDATE document_repositories SET provider='google-drive-desktop',root_device=? WHERE id=?",(str(stat.st_dev+1),self.repo['id']))
        with self.assertRaises(ConnectorError) as error:self.app.repositories._adapter(self.repo['id'])
        self.assertEqual(error.exception.code,'REPOSITORY_ROOT_CHANGED')

    def test_legacy_stalled_search_is_resumed_from_company_level_and_history_preserved(self):
        (self.input/'Horizonte Remoções').mkdir()
        identifier=self.create();run=self.flow.row(identifier);node=next(n for n in self.flow.nodes(identifier) if n['kind']=='repository')
        cp={'pending':[{'id':'Outra empresa/2019','name':'2019','depth':2,'cursor':None}],'seen':[],'probes':[],'pages':277,'folders':1287,'documents':0,'errors':[]}
        self.app.db.execute('INSERT INTO repository_folder_searches VALUES(?,?,?,?,?,?,?,?,NULL,?)',(node['id'],identifier,self.repo['id'],'legacy-search',self.flow.discovery.fingerprint(run,node),'searching',json.dumps(cp),'[]','2026-01-01T00:00:00+00:00'))
        result=self.flow.discovery.step(run,node)
        self.assertEqual(result['state'],'queued');self.assertEqual(self.mappings()[0]['folder_id'],'Horizonte Remoções')
        self.assertEqual(self.flow.discovery.snapshot(node['id'])['pages'],1)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM repository_folder_search_history').fetchone()[0],1)

    def test_strategy_upgrade_preserves_a_valid_user_absence_decision(self):
        identifier=self.create();self.finish(identifier);self.choose(identifier,'absent');self.finish(identifier)
        self.app.db.execute('DELETE FROM repository_folder_search_versions')
        self.assertIn(identifier,self.flow.ready({})['ids'])
        with patch.object(FilesystemDocumentRepository,'list_directory',side_effect=AssertionError('Do not ask again or rescan confirmed absence')):
            self.finish(identifier)
        self.assertEqual(self.node(identifier)['discovery']['state'],'absent')

    def test_strategy_upgrade_applies_an_already_recorded_user_choice(self):
        for name in ['Horizonte Remoções Matriz','Horizonte Remoções Filial']:(self.input/name).mkdir()
        identifier=self.create();self.finish(identifier);choice=self.node(identifier)['discovery']['candidates'][0]
        self.choose(identifier,'select',[choice['id']]);self.app.db.execute('DELETE FROM repository_folder_search_versions')
        self.finish(identifier)
        self.assertEqual(self.mappings()[0]['folder_id'],choice['location'])

    def test_failed_legacy_upgrade_waits_for_source_repair_without_busy_retry(self):
        identifier=self.create();self.finish(identifier);node=self.node(identifier)
        self.app.db.execute('DELETE FROM repository_folder_search_versions')
        self.flow.discovery.failed(node['id'],'CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        self.assertFalse(self.flow.discovery.pending(identifier))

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
