import json
import sqlite3
import unittest
from unittest.mock import patch
from contextlib import contextmanager, nullcontext
from pari_core.postgres import PostgresConnectionConfig
from datetime import datetime, timezone, timedelta
from pari_models.accounting import CustomerEligibility, FiscalIdentity, EligibilityStatus
from pari_core.source_context import SourceContextService, SourceContextError, parse_profile, valid_tax_id


class SourceContextTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.service = SourceContextService(self.db)
        self.db.execute('CREATE TABLE discovery_runs(id TEXT, connector_instance_id TEXT, captured_at TEXT, inventory_json TEXT)')
        self.profile = {'version': 1, 'database': 'ledger', 'reviewed_at': datetime.now(timezone.utc).isoformat(),
                        'directory': {'schema': 'registry', 'relation': 'companies', 'code': 'code', 'name': 'name', 'tax_id': 'tax_id'},
                        'schema_modules': {'ledger': 'accounting'}, 'families': {'ledger.entries': 'accounting_entries'},
                        'eligibility_provider': 'test.provider', 'shared': {'ledger.shared': {'company_column': 'company_id', 'entity': 'shared_entries'}}, 'suffix_width': 5}
        self.service.import_profile('source', self.profile)
        self.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)', ('source', '42', 'Synthetic company', '04252011000110', 'unique_valid_format', datetime.now(timezone.utc).isoformat()))
        columns = [{'name': 'company_id', 'data_type': 'integer'}, {'name': 'date', 'data_type': 'date'}]
        inventory = {'fingerprint': 'a' * 64, 'database_name': 'ledger', 'captured_at': datetime.now(timezone.utc).isoformat(),
                     'relations': [{'schema': 'ledger', 'name': 'entries00042', 'columns': columns},
                                   {'schema': 'ledger', 'name': 'entries00043', 'columns': columns},
                                   {'schema': 'ledger', 'name': 'unknown00042', 'columns': []},
                                   {'schema': 'ledger', 'name': 'shared', 'columns': columns}]}
        self.db.execute('INSERT INTO discovery_runs VALUES(?,?,?,?)', ('run', 'source', inventory['captured_at'], json.dumps(inventory)))

    def tearDown(self):
        self.db.close()

    def test_company_suffix_is_exact_and_metadata_does_not_authorize_collection(self):
        context = self.service.company_context('source', '42')
        locations = {item['relation']: item for item in context['locations']}
        self.assertIn('entries00042', locations)
        self.assertNotIn('entries00043', locations)
        self.assertEqual(locations['entries00042']['scope'], 'reviewed_suffix')
        self.assertEqual(locations['unknown00042']['scope'], 'candidate_only')
        self.assertEqual(locations['shared']['scope'], 'reviewed_company_column')
        self.assertFalse(context['collection_allowed'])
        self.assertFalse(context['company']['eligible'])
        self.assertTrue(all(not item['collection_allowed'] and not item['content_read'] for item in locations.values()))
        self.assertEqual(self.db.execute('SELECT count(*) FROM source_company_maps').fetchone()[0], 1)

    def test_source_instance_and_unknown_company_cannot_cross_scope(self):
        with self.assertRaises(SourceContextError):
            self.service.company_context('different-source', '42')
        with self.assertRaises(SourceContextError):
            self.service.company_context('source', '43')
        with self.assertRaises(SourceContextError):
            self.service.company_context('source', '42', offset=-1)

    def test_only_current_provider_decision_can_enable_reviewed_company_locations(self):
        profile = {**self.profile, 'eligibility_provider': 'test.provider'}
        self.service.import_profile('source', profile)
        now = datetime.now(timezone.utc)
        identity = FiscalIdentity(country='BR', scheme='CNPJ', value='04252011000110', verified=True)
        decision = CustomerEligibility(fiscal_identity=identity, status=EligibilityStatus.ACTIVE, provider_id='test.provider', checked_at=now, valid_until=now + timedelta(minutes=15))
        result = self.service.apply_eligibility('source', 'test.provider', (decision,), 'b' * 64)
        self.assertEqual(result['active'], 1)
        context = self.service.company_context('source', '42')
        self.assertTrue(context['company']['eligible'])
        self.assertTrue(next(item for item in context['locations'] if item['relation'] == 'entries00042')['collection_allowed'])
        self.assertFalse(next(item for item in context['locations'] if item['relation'] == 'unknown00042')['collection_allowed'])
        self.db.execute("UPDATE source_eligibility SET valid_until=?", ((now - timedelta(seconds=1)).isoformat(),))
        self.assertFalse(self.service.companies('source')[0]['eligible'])
        self.assertFalse(self.service.company_context('source', '42')['collection_allowed'])
        with self.assertRaises(SourceContextError):
            self.service.apply_eligibility('source', 'wrong.provider', (decision,), 'b' * 64)

    def test_changing_source_profile_invalidates_directory_and_keeps_profile_history(self):
        self.service.company_context('source', '42')
        self.service.import_profile('source', {**self.profile, 'database': 'different-database'})
        self.assertEqual(self.service.companies('source'), [])
        self.assertEqual(self.db.execute('SELECT count(*) FROM source_mapping_profile_history').fetchone()[0], 2)
        self.assertEqual(self.db.execute('SELECT count(*) FROM source_company_maps').fetchone()[0], 1)

    def test_summary_does_not_connect_without_current_eligibility(self):
        config = PostgresConnectionConfig(host='db.test', database='ledger', username='reader')
        with patch('pari_core.source_context.connect_read_only') as connect:
            with self.assertRaises(SourceContextError):
                self.service.summarize_company('source', '42', config, 'synthetic-password')
        connect.assert_not_called()

    def test_summary_only_queries_reviewed_owner_sources_with_bound_company(self):
        self.service.import_profile('source', {**self.profile, 'eligibility_provider': 'test.provider'})
        now = datetime.now(timezone.utc)
        identity = FiscalIdentity(country='BR', scheme='CNPJ', value='04252011000110', verified=True)
        self.service.apply_eligibility('source', 'test.provider', (CustomerEligibility(fiscal_identity=identity, status=EligibilityStatus.ACTIVE, provider_id='test.provider', checked_at=now, valid_until=now + timedelta(minutes=15)),), 'b' * 64)
        calls = []
        class Connection:
            def transaction(self): return nullcontext()
            def execute(self, query, params):
                calls.append((query, params))
                return self
            def fetchone(self): return (2, now.date(), now.date())
        @contextmanager
        def connect(*args): yield Connection()
        config = PostgresConnectionConfig(host='db.test', database='ledger', username='reader')
        with patch('pari_core.source_context.connect_read_only', side_effect=connect):
            result = self.service.summarize_company('source', '42', config, 'synthetic-password')
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(len(calls), 2)
        self.assertTrue(all('entries00043' not in q and 'unknown00042' not in q for q, _ in calls))
        self.assertEqual(next(params for query, params in calls if 'shared' in query), (42,))
        self.assertTrue(result['aggregates_only'])
        self.assertFalse(result['business_row_values_returned'])

    def test_tax_checksum_and_profile_contract_fail_closed(self):
        self.assertTrue(valid_tax_id('04252011000110'))
        self.assertFalse(valid_tax_id('04252011000111'))
        self.assertFalse(valid_tax_id('00000000000000'))
        self.assertFalse(valid_tax_id('masked***'))
        with self.assertRaises(SourceContextError):
            parse_profile({**self.profile, 'sql': 'SELECT *'})
        with self.assertRaises(SourceContextError):
            parse_profile({**self.profile, 'reviewed_at': '2100-01-01T00:00:00+00:00'})


if __name__ == '__main__':
    unittest.main()
