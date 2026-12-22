from legacy_workflow_fixture import create_legacy
import json,tempfile,unittest
from pathlib import Path
from threading import Barrier,Lock
from unittest.mock import patch
from pari_core.local_app import LocalApplication
from pari_core.workflow import WorkflowService


class SourceSurveyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.app=self.application();self.flow=self.app.workflow
    def application(self):
        app=LocalApplication(self.base/'Private/Database')
        app.fiscal_company=lambda *_:{'tax_id':'04252011000110','name':'Empresa sintética'}
        app.engine.company=app.fiscal_company;app.repositories.eligible=lambda *_:True
        return app
    def tearDown(self):self.app.close();self.temp.cleanup()
    def create(self,mode='sequential'):
        return self.flow.create({'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':False,'survey_mode':mode})['id']
    def sources(self):
        for i,provider in enumerate(['smb','sharepoint-desktop','google-drive-desktop','onedrive-desktop']):
            folder=self.base/str(i);folder.mkdir()
            self.app.repositories.create({'label':'Fonte '+str(i),'root_path':str(folder),'provider':provider})
        self.app.install_connector({'connector_id':'nibo.contador.mcp','label':'Nibo sintético','sample_size':3})
    def settle(self,identifier):
        for _ in range(60):
            state=self.flow.tick({'id':identifier})['state']
            if state in {'needs_attention','completed','paused','cancelled','waiting'}:return
        self.fail('Fluxo não terminou')

    def test_sequential_uses_provider_order_and_finishes_source_before_next(self):
        self.sources();identifier=self.create();seen=[];original=WorkflowService._execute
        def execute(flow,run,node):
            if node['kind'] in {'accounting','repository','fiscal','financial'}:
                seen.append(flow.survey.order(node));cp=json.loads(node['checkpoint_json'])
                flow._update(run,node,'queued' if not cp else 'succeeded','Lote sintético.',{'read':True})
            else:original(flow,run,node)
        with patch.object(WorkflowService,'_execute',execute):self.settle(identifier)
        self.assertEqual(seen,[n for n in range(7) for _ in range(2)])
        view=self.flow.snapshot({'id':identifier});self.assertEqual(view['survey']['percent'],100)
        self.assertEqual([p['title'] for p in view['survey']['phases']],[
            'Levantamento de fontes','Mapeamento e inventário','Padrões e escrituração existente','Extratos e normalização',
            'Comparação e classificação','Consolidação e controles de liberação','Entrega e publicação'])
        self.assertNotEqual(view['selected']['state'],'completed')
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_phase_artifacts').fetchone()[0],3)

    def test_parallel_sources_overlap_and_all_are_visible_as_running(self):
        self.sources();identifier=self.create('parallel');barrier=Barrier(7);lock=Lock();seen=[];original=WorkflowService._execute
        def execute(flow,run,node):
            if node['kind'] in {'accounting','repository','fiscal','financial'}:
                with lock:seen.append(node['id'])
                barrier.wait(timeout=8)
                flow._update(run,node,'succeeded','Leitura simultânea concluída.')
            else:original(flow,run,node)
        with patch.object(WorkflowService,'_parallel_app',lambda _:self.application()),patch.object(WorkflowService,'_execute',execute):
            self.flow.tick({'id':identifier});self.flow.tick({'id':identifier})
        self.assertEqual(len(seen),7)
        self.assertTrue(self.flow.snapshot({'id':identifier})['survey']['complete'])

    def test_one_error_does_not_stop_other_sources_or_release_next_phase(self):
        self.sources();identifier=self.create();original=WorkflowService._execute;seen=[]
        def execute(flow,run,node):
            if node['kind'] in {'accounting','repository','fiscal','financial'}:
                seen.append(flow.survey.order(node))
                if node['kind']=='accounting':raise RuntimeError('Falha sintética')
                flow._update(run,node,'succeeded','Fonte concluída.')
            else:original(flow,run,node)
        with patch.object(WorkflowService,'_execute',execute):self.settle(identifier)
        view=self.flow.snapshot({'id':identifier});self.assertEqual(seen,list(range(7)))
        self.assertEqual(view['survey']['completed'],6);self.assertFalse(view['survey']['complete'])
        self.assertEqual(next(n for n in view['nodes'] if n['kind']=='inventory')['state'],'queued')
        self.assertFalse(self.flow.ready({})['ids'])

    def test_confirmed_empty_folder_completes_survey_without_financial_approval(self):
        folder=self.base/'Empty';folder.mkdir();self.app.repositories.create({'label':'Pasta sem documentos','root_path':str(folder)})
        identifier=self.create();original=WorkflowService._execute
        def execute(flow,run,node):
            if node['kind']=='accounting':flow._update(run,node,'succeeded','Consulta sem dados.')
            else:original(flow,run,node)
        with patch.object(WorkflowService,'_execute',execute):
            self.settle(identifier)
            node=next(n for n in self.flow.snapshot({'id':identifier})['nodes'] if n['kind']=='repository')
            self.assertFalse(self.flow.snapshot({'id':identifier})['survey']['complete'])
            self.flow.discovery.decide({'id':identifier,'node_id':node['id'],'search_id':node['discovery']['id'],'action':'absent','candidate_ids':[]})
            self.settle(identifier)
        view=self.flow.snapshot({'id':identifier});self.assertEqual(view['survey']['percent'],100)
        self.assertTrue(view['survey']['complete']);self.assertNotEqual(view['selected']['state'],'completed')

    def test_upgrade_preserves_node_ids_and_source_checkpoints(self):
        identifier=create_legacy(self.flow,{'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':False})
        nodes=self.flow.nodes(identifier);before={n['id']:n['checkpoint_json'] for n in nodes if n['kind'] in {'accounting','fiscal'}}
        self.flow.upgrade({'id':identifier,'survey_mode':'parallel'})
        after={n['id']:n['checkpoint_json'] for n in self.flow.nodes(identifier)}
        for node,checkpoint in before.items():self.assertEqual(after[node],checkpoint)
        self.assertEqual(len(after),len(nodes)+3)
        self.assertEqual(self.flow.snapshot({'id':identifier})['survey']['version'],2)

    def test_new_api_call_without_mode_still_uses_new_phase_zero_gate(self):
        identifier=self.flow.create({'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':False})['id']
        self.assertEqual(self.flow.snapshot({'id':identifier})['survey']['version'],2)
        self.assertEqual(self.flow.snapshot({'id':identifier})['survey']['mode'],'sequential')
        self.settle(identifier)
        self.assertFalse(self.flow.snapshot({'id':identifier})['survey']['complete'])
        self.assertEqual(next(n for n in self.flow.nodes(identifier) if n['kind']=='inventory')['state'],'queued')

    def test_changing_mode_while_paused_preserves_every_checkpoint(self):
        identifier=self.create('parallel');self.flow.tick({'id':identifier});self.flow.action({'id':identifier,'action':'pause'})
        before=[(n['id'],n['state'],n['checkpoint_json']) for n in self.flow.nodes(identifier)]
        self.flow.upgrade({'id':identifier,'survey_mode':'sequential'})
        self.assertEqual(before,[(n['id'],n['state'],n['checkpoint_json']) for n in self.flow.nodes(identifier)])
        self.assertEqual(self.flow.row(identifier)['state'],'paused')

    def test_parallel_error_is_isolated_from_successful_sources(self):
        self.sources();identifier=self.create('parallel');barrier=Barrier(7);original=WorkflowService._execute
        def execute(flow,run,node):
            if node['kind'] in {'accounting','repository','fiscal','financial'}:
                barrier.wait(timeout=8)
                if node['kind']=='accounting':raise RuntimeError('Falha sintética')
                flow._update(run,node,'succeeded','Concluída independentemente.')
            else:original(flow,run,node)
        with patch.object(WorkflowService,'_parallel_app',lambda _:self.application()),patch.object(WorkflowService,'_execute',execute):
            self.flow.tick({'id':identifier});self.flow.tick({'id':identifier})
        view=self.flow.snapshot({'id':identifier})
        self.assertEqual(view['survey']['completed'],6);self.assertFalse(view['survey']['complete'])
        self.assertEqual(sum(n['state']=='blocked' for n in view['nodes']),1)
