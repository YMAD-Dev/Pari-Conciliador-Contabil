from legacy_workflow_fixture import create_legacy
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import hashlib

from pari_core.local_app import LocalApplication
from pari_sdk.contracts import ConnectorError


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.app=LocalApplication(self.base/'Private/Database')
        self.active=True
        def company(instance,code):
            if not self.active:raise ConnectorError(code='CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
            return {'tax_id':'04252011000110','name':'Empresa sintética','source_instance_id':instance,'company_code':code}
        self.app.fiscal_company=company
        self.app.engine.company=company
        self.app.repositories.eligible=lambda *_:self.active
        self.flow=self.app.workflow
    def tearDown(self):self.app.close();self.temp.cleanup()
    def create(self):return create_legacy(self.flow,{'source_instance_id':'source','company_code':'42','years':[2024,2025],'fiscal_authorized':False})
    def test_short_units_expose_activity_during_work_and_between_polls(self):
        identifier=self.create();observed=[]
        def execute(run,node):
            observer=LocalApplication(self.base/'Private/Database')
            try:observed.append(observer.workflow.snapshot({'id':identifier})['activity'])
            finally:observer.close()
            self.flow._update(run,node,'queued','Próximo lote do processamento.',{})
        with patch.object(self.flow,'_execute',side_effect=execute):self.flow.tick({'id':identifier})
        view=self.flow.snapshot({'id':identifier})
        self.assertEqual(observed,[{'node_id':view['activity']['node_id'],'phase':'running'}])
        self.assertEqual(view['activity']['phase'],'between_units')
        self.assertEqual(next(n for n in view['nodes'] if n['id']==view['activity']['node_id'])['state'],'queued')
        self.flow.action({'id':identifier,'action':'pause'})
        self.assertIsNone(self.flow.snapshot({'id':identifier})['activity'])

    def test_between_unit_activity_expires_and_does_not_highlight_blocked_work(self):
        identifier=self.create()
        def execute(run,node):self.flow._update(run,node,'queued','Próximo lote.',{})
        with patch.object(self.flow,'_execute',side_effect=execute):self.flow.tick({'id':identifier})
        active=self.flow.snapshot({'id':identifier})['activity'];self.assertIsNotNone(active)
        stamp=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat()
        self.app.db.execute("UPDATE workflow_events SET created_at=? WHERE run_id=? AND state='queued'",(stamp,identifier))
        self.assertIsNone(self.flow.snapshot({'id':identifier})['activity'])
        self.app.db.execute("UPDATE workflow_nodes SET state='blocked' WHERE id=?",(active['node_id'],))
        self.assertIsNone(self.flow.snapshot({'id':identifier})['activity'])
    def finish(self,identifier):
        for _ in range(50):
            state=self.flow.tick({'id':identifier})['state']
            if state in {'needs_attention','completed','waiting','cancelled'}:return state
        self.fail('Workflow did not settle')

    def test_real_empty_run_is_pending_not_conciliation_completed(self):
        identifier=self.create();self.assertEqual(self.finish(identifier),'needs_attention')
        view=self.flow.snapshot({'id':identifier})
        self.assertEqual(next(n for n in view['nodes'] if n['kind']=='validation')['state'],'needs_attention')
        self.assertEqual(next(n for n in view['nodes'] if n['kind']=='report')['state'],'succeeded')
        self.assertFalse(self.flow.ready({})['ids'])

    def test_company_scoped_folder_pages_are_collected_and_persisted(self):
        folder=self.base/'Input';folder.mkdir()
        (folder/'bank.csv').write_text('company_tax_id;bank_account;external_id;date;amount;reference;description\n04252011000110;bank-1;bank-txn;2025-01-02;-10.00;;Synthetic\n',encoding='utf-8')
        repo=self.app.repositories.create({'label':'Pasta sintética','root_path':str(folder)})
        self.app.repository_index.map_folder({'id':repo['id'],'folder_id':'','source_instance_id':'source','company_code':'42'})
        identifier=self.create();self.finish(identifier)
        node=next(n for n in self.flow.snapshot({'id':identifier})['nodes'] if n['kind']=='repository')
        self.assertEqual(node['state'],'succeeded');self.assertEqual(node['progress']['documents'],1)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM staged_documents').fetchone()[0],1)
        self.flow.action({'id':identifier,'action':'refresh'});self.finish(identifier)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM staged_documents').fetchone()[0],1)

    def test_unmapped_folder_searches_metadata_without_staging_other_company_file(self):
        folder=self.base/'Input';folder.mkdir();(folder/'secret-other-company.json').write_text('{}')
        self.app.repositories.create({'label':'Sem vínculo','root_path':str(folder)})
        identifier=self.create();self.finish(identifier)
        node=next(n for n in self.flow.snapshot({'id':identifier})['nodes'] if n['kind']=='repository')
        self.assertEqual(node['state'],'needs_attention');self.assertEqual(node['discovery']['state'],'not_found');self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM staged_documents').fetchone()[0],0)

    def test_new_source_updates_existing_graph_without_changing_saved_positions(self):
        identifier=self.create();self.finish(identifier)
        first=self.flow.nodes(identifier)[0]
        self.flow.layout({'id':identifier,'positions':[{'id':first['id'],'x':83,'y':117}]})
        folder=self.base/'Later';folder.mkdir()
        repo=self.app.repositories.create({'label':'Fonte posterior','root_path':str(folder)})
        self.finish(identifier)
        nodes=self.flow.nodes(identifier);added=next(n for n in nodes if n['source_id']==repo['id'])
        self.assertEqual(added['state'],'needs_attention')
        self.assertIn(added['id'],json.loads(next(n for n in nodes if n['kind']=='engine')['dependencies_json']))
        self.assertEqual(next(n for n in nodes if n['id']==first['id'])['x'],83)

    def test_large_accounting_source_does_not_starve_other_sources(self):
        folder=self.base/'Input';folder.mkdir()
        self.app.repositories.create({'label':'Pasta sem vínculo','root_path':str(folder)})
        class Host:
            def workflow_call(inner,payload):
                return {'state':'queued','checkpoint':{'pages':payload.get('checkpoint',{}).get('pages',0)+1}} if payload['operation']=='accounting' else {'valid':True}
        self.app.host_transport=Host();identifier=self.create()
        for _ in range(8):self.flow.tick({'id':identifier})
        nodes=self.flow.snapshot({'id':identifier})['nodes']
        self.assertEqual(next(n for n in nodes if n['kind']=='repository')['state'],'needs_attention')
        self.assertEqual(next(n for n in nodes if n['kind']=='fiscal')['state'],'skipped')
        self.assertEqual(next(n for n in nodes if n['kind']=='accounting')['state'],'queued')

    def test_pause_cancel_and_layout_are_persistent(self):
        identifier=self.create();node=self.flow.snapshot({'id':identifier})['nodes'][0]
        self.flow.layout({'id':identifier,'positions':[{'id':node['id'],'x':200,'y':100}]})
        self.flow.action({'id':identifier,'action':'pause'});self.assertEqual(self.flow.tick({'id':identifier})['state'],'paused')
        self.flow.action({'id':identifier,'action':'resume'});self.assertEqual(self.flow.row(identifier)['state'],'queued')
        self.flow.action({'id':identifier,'action':'cancel'});self.assertEqual(self.flow.tick({'id':identifier})['state'],'cancelled')
        self.assertEqual(self.flow.snapshot({'id':identifier})['nodes'][0]['x'],200)
        with self.assertRaises(ValueError):self.flow.layout({'id':identifier,'positions':[{'id':node['id'],'x':float('nan'),'y':0}]})

    def test_cancel_during_host_read_does_not_start_another_unit(self):
        identifier=self.create();calls=[]
        class Host:
            def workflow_call(inner,payload):
                calls.append(payload['operation'])
                if payload['operation']=='accounting':
                    self.flow.action({'id':identifier,'action':'cancel'})
                    return {'state':'queued','checkpoint':{'pages':1}}
                return {'valid':True}
        self.app.host_transport=Host()
        self.flow.tick({'id':identifier});self.flow.tick({'id':identifier})
        self.assertEqual(self.flow.row(identifier)['state'],'cancelled')
        self.assertEqual(self.flow.tick({'id':identifier})['state'],'cancelled')
        self.assertEqual(calls,['eligibility','accounting'])

    def test_accounting_secret_only_reaches_worker_reader_and_is_never_checkpointed(self):
        identifier=self.create();calls=[]
        class Host:
            def workflow_call(inner,payload):
                calls.append(payload['operation'])
                self.flow.authorize_host({'id':payload['run_id'],'node_id':payload['node_id'],'operation':payload['operation']})
                return {'credential':'synthetic-worker-secret'} if payload['operation']=='accounting' else {'valid':True}
        self.app.host_transport=Host()
        def read(app,p,*,credential_check):
            self.assertEqual(p['password'],'synthetic-worker-secret');credential_check()
            return {'state':'succeeded','checkpoint':{'pages':1,'entries':2}}
        with patch('pari_core.accounting_source.read_page',side_effect=read):
            self.flow.tick({'id':identifier});self.flow.tick({'id':identifier})
        self.assertEqual(calls,['eligibility','accounting','accounting'])
        self.assertNotIn('synthetic-worker-secret','\n'.join(self.app.db.iterdump()))

    def test_fiscal_cooldown_allows_other_steps_without_new_fiscal_request(self):
        class Host:
            def workflow_call(inner,payload):
                if payload['operation']=='fiscal-status':return {'available':True}
                if payload['operation']=='accounting':return {'state':'blocked','code':'WORKFLOW_SOURCE_CAPABILITY_REQUIRED'}
                return {'valid':True}
        self.app.host_transport=Host()
        until=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        self.app.db.execute('INSERT INTO fiscal_cursors(tax_id,last_nsu,max_nsu,next_allowed) VALUES(?,?,?,?)',('04252011000110','000000000000000','000000000000000',until))
        identifier=create_legacy(self.flow,{'source_instance_id':'source','company_code':'42','years':[2025],'fiscal_authorized':True})
        for _ in range(12):self.flow.tick({'id':identifier})
        nodes=self.flow.snapshot({'id':identifier})['nodes']
        fiscal=next(n for n in nodes if n['kind']=='fiscal')
        self.assertEqual((fiscal['state'],fiscal['next_allowed']),('waiting',until))
        self.assertEqual(next(n for n in nodes if n['kind']=='report')['state'],'succeeded')
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM fiscal_jobs').fetchone()[0],0)

    def test_revoked_eligibility_prevents_next_source_read(self):
        identifier=self.create();self.flow.tick({'id':identifier});self.active=False
        self.finish(identifier)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM staged_documents').fetchone()[0],0)
        self.assertTrue(any(n['state']=='blocked' for n in self.flow.snapshot({'id':identifier})['nodes']))

    def test_resume_renews_expired_eligibility_before_any_source_read(self):
        identifier=self.create();self.flow.tick({'id':identifier})
        self.flow.action({'id':identifier,'action':'pause'});self.active=False;calls=[]
        class Host:
            def workflow_call(inner,payload):
                calls.append(payload['operation'])
                self.assertEqual(payload['operation'],'eligibility');self.active=True
                return {'valid':True}
        self.app.host_transport=Host()
        self.assertEqual(self.flow.action({'id':identifier,'action':'resume'})['state'],'queued')
        self.assertFalse(self.active)
        self.flow.tick({'id':identifier})
        self.assertEqual(calls,['eligibility'])
        self.assertTrue(self.active)

    def test_changed_inputs_invalidate_engine_and_keep_previous_report(self):
        identifier=self.create();self.finish(identifier)
        revision=self.flow.row(identifier)['revision']
        old_count=self.app.db.execute('SELECT COUNT(*) FROM engine_runs').fetchone()[0]
        self.app.db.execute("INSERT INTO engine_inputs VALUES('aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee','source','42','missing.json',?,1,?)",('a'*64,datetime.now(timezone.utc).isoformat()))
        self.assertIn(identifier,self.flow.ready({})['ids']);self.finish(identifier)
        self.assertGreater(self.flow.row(identifier)['revision'],revision)
        self.assertGreater(self.app.db.execute('SELECT COUNT(*) FROM engine_runs').fetchone()[0],old_count)

    def test_private_host_requests_require_live_lease_and_matching_node_kind(self):
        identifier=self.create();node=self.flow.snapshot({'id':identifier})['nodes'][0]
        with self.assertRaises(ValueError):self.flow.authorize_host({'id':identifier,'node_id':node['id'],'operation':'eligibility'})

        self.app.db.execute("UPDATE workflow_runs SET state='running',lease_token='test-token',lease_until=? WHERE id=?",((datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat(),identifier))
        self.app.db.execute("UPDATE workflow_nodes SET state='running' WHERE id=?",(node['id'],))
        self.assertEqual(self.flow.authorize_host({'id':identifier,'node_id':node['id'],'operation':'eligibility'})['company_code'],'42')
        with self.assertRaises(ValueError):self.flow.authorize_host({'id':identifier,'node_id':node['id'],'operation':'accounting'})
        self.flow.action({'id':identifier,'action':'cancel'})
        with self.assertRaises(ValueError):self.flow.authorize_host({'id':identifier,'node_id':node['id'],'operation':'eligibility'})

    def test_expired_worker_lease_recovers_only_its_running_engine(self):
        identifier=self.create()
        job=self.app.engine.queue({'source_instance_id':'source','company_code':'42','years':[2025]})
        self.app.db.execute('INSERT INTO workflow_engine_links VALUES(?,?,1)',(job['id'],identifier))
        self.app.db.execute("UPDATE engine_runs SET state='running' WHERE id=?",(job['id'],))
        self.app.db.execute("UPDATE workflow_runs SET state='running',lease_token='expired',lease_until=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),identifier))
        self.assertIn(identifier,self.flow.ready({})['ids'])
        self.assertEqual(self.app.db.execute('SELECT state FROM engine_runs WHERE id=?',(job['id'],)).fetchone()[0],'interrupted')

    def test_incremental_processing_survives_cancellation_and_reuses_parse_cache(self):
        from test_accounting_engine import document,chart,invoice,bank,entry
        content=document([chart(),invoice(),bank(),entry('entry-a',6000),entry('entry-b',4000)])
        file_id=str(uuid4());folder=self.app.directory.parent/'EngineIncoming';folder.mkdir()
        (folder/(file_id+'.bin')).write_bytes(content)
        scope={'source_instance_id':'source','company_code':'42'}
        self.app.engine.ingest({**scope,'id':file_id,'name':'evidence.json','sha256':hashlib.sha256(content).hexdigest(),'size':len(content)})
        job=self.app.engine.queue({**scope,'years':[2024,2025]})
        first=self.app.engine.run({'id':job['id']},incremental=True,source_gaps=[])
        self.assertEqual((first['state'],first['processed']),('queued',1))
        self.assertEqual(self.app.engine.run({'id':job['id']},incremental=True,source_gaps=[],cancel_check=lambda:False)['state'],'interrupted')
        with patch('pari_core.engine_incremental.extract',side_effect=AssertionError('Must reuse document checkpoint')):
            self.assertEqual(self.app.engine.run({'id':job['id']},incremental=True,source_gaps=[])['state'],'succeeded')
        original=self.app.engine.report({**scope,'id':job['id']})['report']
        self.assertEqual((original['bank_movements'],original['matched_bank_movements']),(1,1))
        second=self.app.engine.queue({**scope,'years':[2024,2025]})
        with patch('pari_core.engine_incremental.extract',side_effect=AssertionError('Must reuse immutable parse cache')):
            self.assertEqual(self.app.engine.run({'id':second['id']},incremental=True,source_gaps=[])['processed'],1)
            self.assertEqual(self.app.engine.run({'id':second['id']},incremental=True,source_gaps=[])['state'],'succeeded')
        self.assertEqual(len(self.app.engine.report({**scope,'id':second['id']})['report']['facts']),5)

    def test_integrity_change_before_finalization_excludes_document_facts(self):
        content=b'company_tax_id;bank_account;external_id;date;amount;reference;description\n04252011000110;bank-1;bank-txn;2025-01-02;-10.00;;Synthetic\n'
        file_id=str(uuid4());folder=self.app.directory.parent/'EngineIncoming';folder.mkdir()
        private_file=folder/(file_id+'.bin');private_file.write_bytes(content)
        scope={'source_instance_id':'source','company_code':'42'}
        self.app.engine.ingest({**scope,'id':file_id,'name':'bank.csv','sha256':hashlib.sha256(content).hexdigest(),'size':len(content)})
        job=self.app.engine.queue({**scope,'years':[2025]})
        self.app.engine.run({'id':job['id']},incremental=True,source_gaps=[])
        private_file.write_bytes(b'changed')
        self.app.engine.run({'id':job['id']},incremental=True,source_gaps=[])
        report=self.app.engine.report({**scope,'id':job['id']})['report']
        self.assertEqual(report['bank_movements'],0)
        self.assertEqual(report['extractions'][0]['error_code'],'DOCUMENT_STORAGE_CHANGED')



if __name__=='__main__':unittest.main()
