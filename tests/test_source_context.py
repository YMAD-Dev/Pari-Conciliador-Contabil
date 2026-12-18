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

    def configure_dimension(self):
        definition = {'label': 'Categoria revisada', 'column': 'kind', 'labels': {'X': 'Categoria confirmada'},
                      'evidence_sha256': ['e' * 64], 'notes': 'Aplicar apenas os codigos documentados.'}
        company = tuple(self.db.execute('SELECT * FROM source_company_directory').fetchone())
        self.service.import_profile('source', {**self.profile, 'dimensions': {'shared_entries': {'category': definition}}})
        self.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)', company)
        inventory = json.loads(self.db.execute('SELECT inventory_json FROM discovery_runs').fetchone()[0])
        next(r for r in inventory['relations'] if r['name'] == 'shared')['columns'].append({'name': 'kind', 'data_type': 'character varying'})
        self.db.execute('UPDATE discovery_runs SET inventory_json=?', (json.dumps(inventory),))
        now = datetime.now(timezone.utc)
        identity = FiscalIdentity(country='BR', scheme='CNPJ', value='04252011000110', verified=True)
        self.service.apply_eligibility('source', 'test.provider', (CustomerEligibility(fiscal_identity=identity, status=EligibilityStatus.ACTIVE, provider_id='test.provider', checked_at=now, valid_until=now + timedelta(minutes=15)),), 'a' * 64)
        return definition

    def dimension_summary(self, groups):
        calls = []
        now = datetime.now(timezone.utc)
        class Connection:
            def transaction(self): return nullcontext()
            def execute(self, query, params): calls.append((query, params)); return self
            def fetchone(self): return (3, now.date(), now.date())
            def fetchall(self): return groups
        @contextmanager
        def connect(*args): yield Connection()
        with patch('pari_core.source_context.connect_read_only', side_effect=connect):
            result = self.service.summarize_company('source', '42', PostgresConnectionConfig(host='db.test', database='ledger', username='reader'), 'synthetic-password')
        classified = next(r for r in result['sources'] if r.get('entity') == 'shared_entries')
        return result, classified, calls

    def test_documented_dimensions_bind_company_and_preserve_unknown_and_null_codes(self):
        self.configure_dimension()
        result, source, calls = self.dimension_summary([('X', 1), ('Z', 1), (None, 1)])
        self.assertEqual(result['status'], 'PARTIAL')
        classification = source['classifications'][0]
        self.assertEqual(classification['status'], 'UNMAPPED_CODES')
        self.assertTrue(classification['groups'][0]['mapped'])
        self.assertTrue(all(not g['mapped'] for g in classification['groups'][1:]))
        query, params = next(c for c in calls if 'GROUP BY' in c[0])
        self.assertIn('WHERE "company_id" IN (%s)', query)
        self.assertEqual(params, (42,))

    def test_dimensions_reject_unproven_rules_and_bound_group_cardinality(self):
        definition = self.configure_dimension()
        with self.assertRaises(SourceContextError):
            parse_profile({**self.profile, 'dimensions': {'shared_entries': {'category': {**definition, 'evidence_sha256': []}}}})
        result, source, _ = self.dimension_summary([(str(n), 1) for n in range(33)])
        self.assertEqual(source['classifications'][0]['status'], 'LIMIT_EXCEEDED')
        self.assertEqual(source['classifications'][0]['groups'], [])
        self.assertEqual(result['status'], 'PARTIAL')

    def test_dimensions_detect_changed_source_and_accept_exact_supported_codes(self):
        self.configure_dimension()
        result, source, _ = self.dimension_summary([('X', 2)])
        self.assertEqual(source['classifications'][0]['status'], 'SOURCE_CHANGED')
        result, source, _ = self.dimension_summary([('X', 3)])
        self.assertEqual(source['classifications'][0]['status'], 'COMPLETE')
        self.assertEqual(result['status'], 'PASS')

    def test_sign_dimension_requires_numeric_source_and_keeps_nonfinite_unmapped(self):
        self.configure_dimension()
        profile = self.service.profile('source')
        definition = profile['dimensions']['shared_entries']['category']
        definition.update(mode='sign', labels={'negative': 'Debito revisado', 'positive': 'Credito revisado'})
        self.db.execute('UPDATE source_mapping_profiles SET profile_json=? WHERE instance_id=?', (json.dumps(parse_profile(profile)), 'source'))
        _, source, _ = self.dimension_summary([('negative', 3)])
        self.assertEqual(source['classifications'][0]['status'], 'UNSUPPORTED_TYPE')
        inventory = json.loads(self.db.execute('SELECT inventory_json FROM discovery_runs').fetchone()[0])
        next(c for r in inventory['relations'] if r['name'] == 'shared' for c in r['columns'] if c['name'] == 'kind')['data_type'] = 'double precision'
        self.db.execute('UPDATE discovery_runs SET inventory_json=?', (json.dumps(inventory),))
        result, source, calls = self.dimension_summary([('negative', 1), ('positive', 1), ('non_finite', 1)])
        self.assertEqual(result['status'], 'PARTIAL')
        self.assertFalse(source['classifications'][0]['groups'][-1]['mapped'])
        query, params = next(c for c in calls if 'GROUP BY' in c[0])
        self.assertIn("::text IN ('NaN','Infinity','-Infinity')", query)
        self.assertIn('WHERE "company_id" IN (%s)', query)
        self.assertEqual(params, (42,))
        definition['labels']['non_finite'] = 'Credito'
        with self.assertRaises(SourceContextError):
            parse_profile(profile)

    def test_trusted_snapshot_requires_current_provider_and_unique_exact_tax_identity(self):
        now = datetime.now(timezone.utc)
        payload = {'provider_id': 'test.provider', 'checked_at': now.isoformat(),
                   'valid_until': (now + timedelta(minutes=15)).isoformat(), 'evidence_sha256': 'c' * 64,
                   'records': [{'external_id': 'provider-1', 'tax_id': '04.252.011/0001-10', 'active': True}]}
        self.assertEqual(self.service.apply_provider_snapshot('source', payload)['active'], 1)
        self.assertTrue(self.service.companies('source')[0]['eligible'])
        duplicate_tax = {**payload, 'records': payload['records'] + [{'external_id': 'provider-2', 'tax_id': '04252011000110', 'active': True}]}
        self.assertEqual(self.service.apply_provider_snapshot('source', duplicate_tax)['active'], 0)
        self.assertFalse(self.service.companies('source')[0]['eligible'])
        with self.assertRaises(SourceContextError):
            self.service.apply_provider_snapshot('source', {**payload, 'provider_id': 'other.provider'})
        for bad in [
            {**payload, 'valid_until': (now + timedelta(days=1)).isoformat()},
            {**payload, 'records': payload['records'] * 2},
            {**payload, 'records': [{'external_id': 'provider-1', 'tax_id': '04252011000110', 'active': 'true'}]},
        ]:
            with self.assertRaises(SourceContextError):
                self.service.apply_provider_snapshot('source', bad)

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

    def test_family_link_binds_document_role_and_exact_company_suffix(self):
        company = tuple(self.db.execute('SELECT * FROM source_company_directory').fetchone())
        rule = {'target_relation':'ledger.parties','source_family':'ledger.documents','source_key':'party_id',
                'target_key':'id','source_filter':{'column':'kind','equals':'IN'}}
        profile = {**self.profile, 'families':{**self.profile['families'],'ledger.documents':'documents'},
                   'family_links':{'incoming_parties':rule}}
        with self.assertRaises(SourceContextError):
            parse_profile({**profile,'family_links':{'incoming_parties':{**rule,'source_family':'unreviewed.family'}}})
        self.service.import_profile('source', profile)
        self.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)', company)
        inventory = json.loads(self.db.execute('SELECT inventory_json FROM discovery_runs').fetchone()[0])
        inventory['relations'] += [
            {'schema':'ledger','name':'parties','columns':[{'name':'id','data_type':'character varying'}]},
            *[{'schema':'ledger','name':'documents'+suffix,'columns':[{'name':'party_id','data_type':'character varying'},{'name':'kind','data_type':'character varying'}]} for suffix in ['00042','00043']]]
        self.db.execute('UPDATE discovery_runs SET inventory_json=?',(json.dumps(inventory),))
        now = datetime.now(timezone.utc)
        identity = FiscalIdentity(country='BR',scheme='CNPJ',value='04252011000110',verified=True)
        self.service.apply_eligibility('source','test.provider',(CustomerEligibility(fiscal_identity=identity,status=EligibilityStatus.ACTIVE,provider_id='test.provider',checked_at=now,valid_until=now+timedelta(minutes=15)),),'a'*64)
        calls=[]
        class Connection:
            def transaction(self):return nullcontext()
            def execute(self,query,params):calls.append((query,params));self.query=query;return self
            def fetchone(self):
                if 'NOT EXISTS' in self.query:return (3,0,1)
                return (2,now.date(),now.date()) if 'entries00042' in self.query or '"shared"' in self.query else (2,)
        @contextmanager
        def connect(*args):yield Connection()
        with patch('pari_core.source_context.connect_read_only',side_effect=connect):
            result=self.service.summarize_company('source','42',PostgresConnectionConfig(host='db.test',database='ledger',username='reader'),'synthetic-password')
        linked=next(s for s in result['sources'] if s.get('entity')=='incoming_parties')
        self.assertEqual(linked['status'],'PARTIAL')
        self.assertEqual(linked['link_coverage']['missing_reference_records'],1)
        query,params=next(c for c in calls if 'FROM "ledger"."parties" WHERE' in c[0])
        self.assertIn('FROM "ledger"."documents00042" WHERE "kind"=%s',query)
        self.assertEqual(params,('IN',))
        self.assertTrue(all('documents00043' not in q for q,_ in calls))
        profile['family_links']['incoming_parties'] = {**rule,'target_relation':'ledger.documents00043','target_key':'party_id'}
        self.db.execute('UPDATE source_mapping_profiles SET profile_json=? WHERE instance_id=?',(json.dumps(parse_profile(profile)),'source'))
        location = next(s for s in self.service.company_context('source','42')['locations'] if s.get('entity')=='incoming_parties')
        self.assertEqual(location['scope'],'candidate_only')
        self.assertFalse(location['collection_allowed'])

    def test_linked_accounts_use_only_plan_assigned_to_bound_company(self):
        link = {'entity': 'chart_accounts', 'source_relation': 'ledger.shared',
                'source_company_column': 'company_id', 'source_key': 'plan_id', 'target_key': 'plan_id'}
        with self.assertRaises(SourceContextError):
            parse_profile({**self.profile, 'linked': {'ledger.accounts': {**link, 'source_company_column': 'unreviewed_id'}}})
        company = tuple(self.db.execute('SELECT * FROM source_company_directory').fetchone())
        self.service.import_profile('source', {**self.profile, 'linked': {'ledger.accounts': link}})
        self.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)', company)
        inventory = json.loads(self.db.execute('SELECT inventory_json FROM discovery_runs').fetchone()[0])
        next(r for r in inventory['relations'] if r['name'] == 'shared')['columns'].append({'name': 'plan_id', 'data_type': 'integer'})
        inventory['relations'].append({'schema': 'ledger', 'name': 'accounts', 'columns': [{'name': 'plan_id', 'data_type': 'integer'}]})
        self.db.execute('UPDATE discovery_runs SET inventory_json=?', (json.dumps(inventory),))
        now = datetime.now(timezone.utc)
        identity = FiscalIdentity(country='BR', scheme='CNPJ', value='04252011000110', verified=True)
        self.service.apply_eligibility('source', 'test.provider', (CustomerEligibility(fiscal_identity=identity, status=EligibilityStatus.ACTIVE, provider_id='test.provider', checked_at=now, valid_until=now + timedelta(minutes=15)),), 'a' * 64)
        calls = []
        missing_references = 0
        class Connection:
            def transaction(self): return nullcontext()
            def execute(self, query, params): calls.append((query, params)); self.query = query; return self
            def fetchone(self):
                if 'NOT EXISTS' in self.query: return (2, 0, missing_references)
                return (2,) if 'FROM "ledger"."accounts"' in self.query else (2, now.date(), now.date())
        @contextmanager
        def connect(*args): yield Connection()
        with patch('pari_core.source_context.connect_read_only', side_effect=connect):
            result = self.service.summarize_company('source', '42', PostgresConnectionConfig(host='db.test', database='ledger', username='reader'), 'synthetic-password')
        self.assertEqual(result['status'], 'PASS')
        query, params = next(c for c in calls if 'FROM "ledger"."accounts"' in c[0])
        self.assertIn('"plan_id" IN (SELECT DISTINCT "plan_id" FROM "ledger"."shared" WHERE "company_id" IN (%s))', query)
        self.assertEqual(params, (42,))
        coverage_query, coverage_params = next(c for c in calls if 'NOT EXISTS' in c[0])
        self.assertIn('s."company_id" IN (%s)', coverage_query)
        self.assertIn('t."plan_id"=s."plan_id"', coverage_query)
        self.assertEqual(coverage_params, (42,))
        self.assertEqual(next(s for s in result['sources'] if s.get('entity') == 'chart_accounts')['link_coverage']['missing_reference_records'], 0)
        missing_references = 1
        with patch('pari_core.source_context.connect_read_only', side_effect=connect):
            partial = self.service.summarize_company('source', '42', PostgresConnectionConfig(host='db.test', database='ledger', username='reader'), 'synthetic-password')
        self.assertEqual(partial['status'], 'PARTIAL')
        linked_source = next(s for s in partial['sources'] if s.get('entity') == 'chart_accounts')
        self.assertEqual(linked_source['link_coverage']['status'], 'MISSING_REFERENCES')
        self.assertEqual(linked_source['link_coverage']['missing_reference_records'], 1)


if __name__ == '__main__':
    unittest.main()
