from datetime import datetime, timedelta, timezone
import json
import unittest

import test_ai_bridge as fixtures
from pari_core.local_app import LocalApplication, AppError
from pari_core.assistant import interpret_local
from pari_core.mcp_server import McpServer


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.AiBridgeTests()
        self.fixture.setUp()
        self.app = self.fixture.app

    def tearDown(self):
        self.fixture.tearDown()

    def session(self, text='Concilie a Empresa Sintética de 2024 e 2025'):
        identifier = self.app.dispatch('ai.session.create', {})['id']
        return self.app.dispatch('ai.message', {'id': identifier, 'revision': 1, 'text': text})

    def approval(self, view, **changes):
        s = view['selected']
        return {'id': s['id'], 'revision': s['revision'], 'source_instance_id': self.fixture.source,
            'company_code': '42', 'fiscal_authorized': False, 'survey_mode': 'parallel', **changes}

    def test_natural_language_ranges_and_clarification(self):
        view = self.session('Concilie a Empresa Sintética')
        self.assertIsNone(view['selected']['proposal'])
        view = self.app.dispatch('ai.message', {'id': view['selected']['id'], 'revision': 2, 'text': '2024 a 2025'})
        self.assertEqual(view['selected']['years'], [2024, 2025])
        self.assertEqual(view['selected']['proposal']['status'], 'ready')
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 0)
        self.assertEqual(interpret_local('Concilie Oficina Exemplo nos anos 2024 e 2025')['company_query'], 'Oficina Exemplo')
        for text in ['Quero conciliar a Empresa Sintética de 2025', 'Faça a conciliação bancária da Empresa Sintética em 2025']:
            self.assertEqual(self.session(text)['selected']['proposal']['status'], 'ready')
        with self.assertRaises(ValueError): interpret_local('Concilie Exemplo de 2025 a 2024')

    def test_session_restart_and_history_are_isolated(self):
        first, second = self.session(), self.session('Concilie Outra Empresa de 2025')
        self.app.close()
        self.fixture.app = self.app = LocalApplication(self.fixture.app.directory)
        restored = self.app.dispatch('ai.snapshot', {'id': first['selected']['id']})
        self.assertEqual(restored['selected'], first['selected'])
        self.assertNotIn('Outra Empresa', json.dumps(restored['messages']))
        with self.assertRaises(AppError):
            self.app.dispatch('ai.approve', self.approval(second))

    def test_approval_is_scoped_idempotent_and_uses_existing_workflow(self):
        view = self.session()
        approval = self.approval(view)
        result = self.app.dispatch('ai.approve', approval)
        self.assertEqual(self.app.dispatch('ai.approve', approval)['id'], result['id'])
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 1)
        stored = self.app.workflow.row(result['id'])
        self.assertEqual(json.loads(stored['request_json'])['years'], [2024, 2025])
        self.assertFalse(json.loads(stored['request_json'])['fiscal_authorized'])
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', {**approval, 'fiscal_authorized': True})
        current = self.app.dispatch('ai.snapshot', {'id': view['selected']['id']})
        cancelled = self.app.dispatch('ai.cancel', {'id': current['selected']['id'], 'revision': current['selected']['revision']})
        self.assertEqual(cancelled['activity']['state'], 'cancelled')
        # Public event stream omits checkpoint, raw source errors and credentials.
        self.assertEqual(set(cancelled['activity']['events'][0]), {'sequence', 'state', 'created_at'})
        self.assertNotIn('checkpoint_json', json.dumps(cancelled))

    def test_expired_proposal_revoked_activity_and_unknown_company_block_approval(self):
        view = self.session()
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', self.approval(view, company_code='other'))
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', self.approval(view, fiscal_authorized='yes'))
        self.app.db.execute('UPDATE ai_sessions SET updated_at=?', ((datetime.now(timezone.utc)-timedelta(minutes=16)).isoformat(),))
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', self.approval(view))
        view = self.session()
        self.app.db.execute("UPDATE source_eligibility SET status='inactive'")
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', self.approval(view))
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 0)

    def test_stale_messages_and_cancelled_interpretations_cannot_overwrite_proposal(self):
        view = self.session()
        identifier = view['selected']['id']
        with self.assertRaises(AppError): self.app.dispatch('ai.message', {'id': identifier, 'revision': 1, 'text': '2025'})
        self.app.dispatch('ai.cancel', {'id': identifier, 'revision': 2})
        with self.assertRaises(AppError):
            self.app.dispatch('ai.interpret.result', {'id': identifier, 'revision': 2, 'text': '2025', 'intent': {'company_query': 'Sintética', 'years': [2025]}})

    def test_identity_change_under_same_company_code_invalidates_approval(self):
        view = self.session()
        original = self.app.fiscal_company
        self.app.fiscal_company = lambda source, company: {**original(source, company), 'tax_id': '11222333000181'}
        with self.assertRaises(AppError):
            self.app.dispatch('ai.approve', self.approval(view))
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 0)

    def test_secrets_and_model_extra_authority_are_rejected_before_persistence(self):
        identifier = self.app.dispatch('ai.session.create', {})['id']
        for text in ['senha: synthetic-secret', 'Authorization Bearer synthetic-value', 'password=synthetic']:
            with self.assertRaises(AppError): self.app.dispatch('ai.message', {'id': identifier, 'revision': 1, 'text': text})
        with self.assertRaises(AppError):
            self.app.dispatch('ai.interpret.result', {'id': identifier, 'revision': 1, 'text': 'Concilie Sintética de 2025',
                'intent': {'company_query': 'Sintética', 'years': [2025], 'fiscal_authorized': True}})
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM ai_messages').fetchone()[0], 0)

    def test_link_and_workflow_creation_rollback_together(self):
        view = self.session()
        # Simulate a writer winning immediately before the final transactional link.
        original = self.app.workflow.create
        def stale_link(p, *, on_created):
            self.app.db.execute('UPDATE ai_sessions SET revision=revision+1 WHERE id=?', (view['selected']['id'],))
            return original(p, on_created=on_created)
        self.app.workflow.create = stale_link
        with self.assertRaises(AppError): self.app.dispatch('ai.approve', self.approval(view))
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 0)
        self.assertIsNone(self.app.assistant.row(view['selected']['id'])['workflow_id'])

    def test_ambiguous_companies_require_a_choice_and_selected_scope_is_preserved(self):
        other = self.fixture.add_source('Empresa Sintética Filial')
        view = self.session()
        self.assertEqual(view['selected']['proposal']['status'], 'needs_selection')
        created = self.app.dispatch('ai.approve', self.approval(view, source_instance_id=other))
        self.assertEqual(self.app.workflow.row(created['id'])['source_instance_id'], other)

    def test_mcp_scopes_sessions_and_never_exposes_approval_or_global_history(self):
        desktop = self.session()
        server = McpServer(self.app)
        def call(method, params=None):
            return server.handle({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})
        self.assertIn('error', call('tools/list'))
        self.assertIn('result', call('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}))
        server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        names = [t['name'] for t in call('tools/list')['result']['tools']]
        self.assertNotIn('ai.approve', names)
        def tool(name, args):return call('tools/call', {'name': name, 'arguments': args})
        self.assertTrue(tool('pari_session_status', {'id': desktop['selected']['id']})['result']['isError'])
        result = tool('pari_propose_reconciliation', {'company_query': 'Sintética', 'years': [2025]})['result']
        self.assertFalse(result['isError'])
        body = json.loads(result['content'][0]['text'])
        self.assertNotIn('sessions', body)
        identifier = body['selected']['id']
        self.assertFalse(tool('pari_session_status', {'id': identifier})['result']['isError'])
        self.assertTrue(tool('pari_propose_reconciliation', {'company_query': 'Sintética', 'years': [2025], 'fiscal_authorized': True})['result']['isError'])
        self.assertEqual(self.app.db.execute('SELECT count(*) FROM workflow_runs').fetchone()[0], 0)


if __name__ == '__main__':unittest.main()
