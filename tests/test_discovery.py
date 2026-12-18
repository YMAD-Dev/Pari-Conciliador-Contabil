from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from pari_core.discovery import DATABASES_SQL, AlterdataDiscoveryService, DiscoveryContextStore
from pari_core.postgres import PostgresConnectionConfig
from pari_sdk.discovery.postgres import (
    DiscoveryError,
    EligibleCompany,
    PostgresCatalogScanner,
    map_company_coverage,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.description = None

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self):
        self.calls = []

    def execute(self, query, params=()):
        self.calls.append((query, tuple(params)))
        if "pg_catalog.pg_class AS c" in query:
            rows = [
                {"schema_name": "contabil", "relation_name": "accounting_entries", "relation_kind": "r", "comment": None},
                {"schema_name": "contabil", "relation_name": "accounting_lines", "relation_kind": "r", "comment": None},
                {"schema_name": "payroll", "relation_name": "folha_pagamento", "relation_kind": "v", "comment": "view"},
                {"schema_name": "custom", "relation_name": "misc", "relation_kind": "m", "comment": None},
            ]
        elif "information_schema.columns" in query:
            rows = [
                {"schema_name": "contabil", "relation_name": "accounting_entries", "column_name": "entry_id", "data_type": "bigint", "is_nullable": "NO", "ordinal_position": 1},
                {"schema_name": "contabil", "relation_name": "accounting_entries", "column_name": "company_id", "data_type": "text", "is_nullable": "NO", "ordinal_position": 2},
                {"schema_name": "contabil", "relation_name": "accounting_entries", "column_name": "entry_date", "data_type": "date", "is_nullable": "YES", "ordinal_position": 3},
                {"schema_name": "contabil", "relation_name": "accounting_lines", "column_name": "entry_id", "data_type": "bigint", "is_nullable": "NO", "ordinal_position": 1},
                {"schema_name": "contabil", "relation_name": "accounting_lines", "column_name": "amount", "data_type": "numeric", "is_nullable": "NO", "ordinal_position": 2},
                {"schema_name": "payroll", "relation_name": "folha_pagamento", "column_name": "idempresa", "data_type": "integer", "is_nullable": "NO", "ordinal_position": 1},
                {"schema_name": "custom", "relation_name": "misc", "column_name": "payload", "data_type": "jsonb", "is_nullable": "YES", "ordinal_position": 1},
            ]
        elif "pg_catalog.pg_constraint AS con" in query:
            rows = [
                {"schema_name": "contabil", "relation_name": "accounting_entries", "constraint_name": "pk_entries", "constraint_type": "p", "source_columns": ["entry_id"], "target_schema": None, "target_relation": None, "target_columns": None},
                {"schema_name": "contabil", "relation_name": "accounting_lines", "constraint_name": "fk_entry", "constraint_type": "f", "source_columns": ["entry_id"], "target_schema": "contabil", "target_relation": "accounting_entries", "target_columns": ["entry_id"]},
                {"schema_name": "payroll", "relation_name": "folha_pagamento", "constraint_name": "fk_company", "constraint_type": "f", "source_columns": ["idempresa"], "target_schema": "contabil", "target_relation": "company", "target_columns": ["company_id"]},
            ]
        elif "pg_catalog.pg_index AS ind" in query:
            rows = [
                {"schema_name": "contabil", "relation_name": "accounting_entries", "index_name": "pk_entries_idx", "is_unique": True, "is_primary": True, "is_valid": True, "columns": ["entry_id"]},
            ]
        elif query.startswith("SELECT EXISTS"):
            rows = [{"present": bool(params and params[0] in {"42", 42})}]
        else:
            raise AssertionError("Unexpected SQL")
        return FakeCursor(rows)


class PostgresDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.connection = FakeConnection()

    def test_scans_all_visible_relation_kinds_and_keeps_unknown_objects(self):
        inventory = PostgresCatalogScanner().scan(self.connection)
        self.assertEqual(len(inventory.relations), 4)
        self.assertEqual({item.kind for item in inventory.relations}, {"r", "v", "m"})
        accounting = inventory.relations[0]
        self.assertEqual(accounting.module_candidates, ("accounting",))
        self.assertEqual(accounting.primary_key, ("entry_id",))
        self.assertEqual(accounting.indexes[0].columns, ("entry_id",))
        self.assertTrue(accounting.indexes[0].primary)
        self.assertEqual(accounting.company_key_candidates, ("company_id",))
        self.assertEqual(accounting.period_key_candidates, ("entry_date",))
        self.assertEqual(inventory.relations[2].module_candidates, ("payroll",))
        self.assertEqual(inventory.relations[3].module_candidates, ())
        self.assertEqual(len(inventory.fingerprint), 64)

    def test_maps_only_active_verified_companies_with_parameterized_values(self):
        inventory = PostgresCatalogScanner().scan(self.connection)
        companies = [
            EligibleCompany(company_id="active", external_id="42", tax_id="12.345.678/0001-90", active=True, identity_verified=True),
            EligibleCompany(company_id="inactive", external_id="99", tax_id="11222333000199", active=False, identity_verified=True),
            EligibleCompany(company_id="unknown", external_id="77", tax_id="99888777000166", active=True, identity_verified=False),
        ]
        coverage = map_company_coverage(self.connection, inventory, companies)
        self.assertEqual({item.company_id for item in coverage}, {"active"})
        self.assertIn("direct_match", {item.status for item in coverage})
        related = next(item for item in coverage if item.relation == "contabil.accounting_lines")
        self.assertEqual(related.status, "related_candidate")
        self.assertFalse(related.has_records)
        self.assertEqual(related.relationship_path, ("contabil.accounting_entries", "contabil.accounting_lines"))
        checks = [call for call in self.connection.calls if call[0].startswith("SELECT EXISTS")]
        self.assertTrue(checks)
        self.assertTrue(all("%s" in query for query, _ in checks))
        self.assertTrue(all(params in {("42",), (42,)} for _, params in checks))

    def test_auto_discovers_and_inventories_every_accessible_database(self):
        database_connection = sqlite3.connect(":memory:", isolation_level=None)
        database_connection.row_factory = sqlite3.Row
        store = DiscoveryContextStore(database_connection)
        configured = PostgresConnectionConfig(host="db.internal", database=None, username="reader", sslmode="prefer")
        connections = []

        class DatabaseListConnection:
            def execute(self, query, params=()):
                self.query = query
                return FakeCursor([("accounting_db",), ("payroll_db",)])

        @contextmanager
        def fake_connect(config, _password):
            connections.append(config.database)
            yield DatabaseListConnection() if config.database == "postgres" else FakeConnection()

        service = AlterdataDiscoveryService(store)
        with patch("pari_core.discovery.connect_read_only", side_effect=fake_connect):
            discovery = service.discover_postgres("alterdata-instance", configured, "secret", companies=())

        runs = discovery["runs"]
        self.assertEqual(discovery["failed_databases"], [])
        self.assertEqual([item["database"] for item in runs], ["accounting_db", "payroll_db"])
        self.assertEqual([item["relation_count"] for item in runs], [4, 4])
        self.assertEqual(connections, ["postgres", "accounting_db", "payroll_db"])
        inventories = [json.loads(row[0]) for row in database_connection.execute(
            "SELECT inventory_json FROM discovery_runs ORDER BY created_at, id"
        ).fetchall()]
        self.assertEqual({item["database_name"] for item in inventories}, {"accounting_db", "payroll_db"})
        database_connection.close()

    def test_rejects_excessive_company_checks_before_querying(self):
        inventory = PostgresCatalogScanner().scan(self.connection)
        company = EligibleCompany(company_id="active", external_id="42", tax_id="04252011000110", active=True, identity_verified=True)
        existing_calls = len(self.connection.calls)
        with self.assertRaises(DiscoveryError):
            map_company_coverage(self.connection, inventory, [company], max_checks=1)
        self.assertEqual(len(self.connection.calls), existing_calls)

    def test_persists_inventory_and_company_eligibility_locally(self):
        connection = sqlite3.connect(":memory:", isolation_level=None)
        connection.row_factory = sqlite3.Row
        store = DiscoveryContextStore(connection)
        companies = [
            EligibleCompany(company_id="active", external_id="42", tax_id="04252011000110", active=True, identity_verified=True),
            EligibleCompany(company_id="inactive", external_id="99", tax_id="11222333000199", active=False, identity_verified=True),
        ]
        run_id = AlterdataDiscoveryService(store).discover("alterdata-instance", self.connection, companies)
        active = store.latest("alterdata-instance", "active")
        inactive = store.latest("alterdata-instance", "inactive")
        self.assertEqual(active["id"], run_id)
        self.assertEqual(active["mapping_status"], "mapped")
        self.assertTrue(active["eligibility_active"])
        self.assertEqual(inactive["mapping_status"], "not_eligible")
        self.assertEqual(inactive["coverage"], [])
        self.assertNotIn("tax_id", active["inventory"])
        connection.close()


if __name__ == "__main__":
    unittest.main()
