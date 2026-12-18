import tempfile
import unittest
from pathlib import Path

from pari_core.local_app import AppError, LocalApplication


class FakeNiboTransport:
    def __init__(self):
        self.calls = []

    def get_json(self, context, **kwargs):
        self.calls.append((context, kwargs))
        return {"items": [{"scheduleId": "schedule-1", "type": "Credit", "dueDate": "2026-01-30", "value": 10.25}]}


class LocalApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = LocalApplication(Path(self.temp.name))

    def tearDown(self):
        self.app.close()
        self.temp.cleanup()

    def setup_workspace(self, mode="demo"):
        return self.app.dispatch("setup.save", {"workspace_name": "Equipe local", "default_year": 2026, "mode": mode})

    def test_empty_onboarding_stays_empty_and_preferences_use_revision(self):
        state = self.setup_workspace("empty")
        self.assertFalse(state["dashboard"]["synthetic"])
        revision = state["preferences"]["revision"]
        saved = self.app.dispatch("settings.save", {"workspace_name": "Equipe revisada", "default_year": 2026, "expected_revision": revision})
        self.assertEqual(saved["preferences"]["workspace_name"], "Equipe revisada")
        with self.assertRaises(AppError):
            self.app.dispatch("settings.save", {"workspace_name": "Concorrente", "default_year": 2026, "expected_revision": revision})

    def test_synthetic_balance_is_exact_and_opt_in(self):
        self.setup_workspace()
        result = self.app.dispatch("demo.validate", {})
        self.assertEqual((result["status"], result["records"], result["synthetic"]), ("PASS", 5, True))
        self.assertEqual(self.app.bootstrap()["dashboard"]["closing_minor"], 720000)

    def test_connector_test_and_profile_export_are_allowlisted(self):
        self.setup_workspace("empty")
        state = self.app.dispatch("connector.install", {"connector_id": "demo.accounting", "label": "Exemplo", "sample_size": 1})
        instance = state["instances"][0]
        state = self.app.dispatch("connector.test", {"id": instance["id"]})
        self.assertEqual(state["instances"][0]["state"], "healthy")
        profile = self.app.dispatch("profile.export", {})
        serialized = str(profile).lower()
        self.assertNotIn(instance["id"], serialized)
        self.assertNotIn("credential", serialized)
        self.assertFalse(profile["connector_templates"][0]["enabled"])

    def test_imported_profile_never_enables_connections(self):
        profile = {"schema_version": "1.0.0", "preferences": {"workspace_name": "Importado", "default_year": 2026},
                   "connector_templates": [{"connector_id": "demo.documents", "label": "Documentos", "sample_size": 2, "enabled": False}]}
        state = self.app.dispatch("profile.import", {"profile": profile})
        self.assertEqual(len(state["instances"]), 1)
        self.assertFalse(state["instances"][0]["enabled"])
        profile["connector_templates"][0]["enabled"] = True
        with self.assertRaises(AppError):
            self.app.dispatch("profile.import", {"profile": profile})

    def test_alterdata_connection_persists_only_non_secret_settings(self):
        self.setup_workspace("empty")
        state = self.app.dispatch("connector.install", {
            "connector_id": "alterdata.postgres", "label": "PostgreSQL local", "sample_size": 1,
            "host": "db.example.test", "port": 5432, "database": "contabil",
            "username": "pari_reader", "sslmode": "verify-full", "sslrootcert": None,
        })
        instance = state["instances"][0]
        self.assertEqual(instance["configuration"]["host"], "db.example.test")
        self.assertNotIn("password", instance["configuration"])
        self.assertNotIn("secret", instance["configuration"])
        with self.assertRaises(AppError):
            self.app.dispatch("connector.install", {
                "connector_id": "alterdata.postgres", "label": "Invalid TLS", "sample_size": 1,
                "host": "db.example.test", "port": 5432, "database": "contabil",
                "username": "pari_reader", "sslmode": "disable", "sslrootcert": None,
            })

    def test_nibo_mcp_uses_official_oauth_without_manual_company_identifier(self):
        state = self.app.bootstrap()
        self.assertIn("nibo.contador.mcp", {item["id"] for item in state["catalog"]})
        self.assertNotIn("nibo.finance", {item["id"] for item in state["catalog"]})
        state = self.app.dispatch("connector.install", {"connector_id": "nibo.contador.mcp", "label": "Escritorio teste", "sample_size": 1})
        instance = state["instances"][0]
        self.assertEqual(instance["configuration"], {})
        self.assertEqual(instance["manifest"]["authentication"], ["oauth2:pkce"])
        self.assertNotIn("company_id", str(instance["manifest"]["configuration_schema"]))

    def test_nibo_test_uses_scoped_credential_reference_and_host_transport(self):
        self.setup_workspace("empty")
        transport = FakeNiboTransport()
        self.app.host_transport = transport
        state = self.app.dispatch("connector.install", {
            "connector_id": "nibo.finance", "label": "Nibo teste", "sample_size": 1, "company_id": "company-demo-01",
        })
        instance = state["instances"][0]
        self.assertEqual(instance["configuration"]["company_id"], "company-demo-01")
        state = self.app.dispatch("connector.test", {"id": instance["id"], "credential_id": "vault-ref-1"})
        self.assertEqual(state["instances"][0]["state"], "healthy")
        context, request = transport.calls[0]
        self.assertEqual(context.company_ids, frozenset({"company-demo-01"}))
        self.assertEqual(context.granted_permissions, frozenset({"financial.read"}))
        self.assertEqual(context.credential_refs[0].id, "vault-ref-1")
        self.assertEqual(request["origin"], "https://api.nibo.com.br")
        self.assertNotIn("token", request)
        self.assertNotIn("password", request)

    def test_nibo_without_credential_reference_does_not_call_provider(self):
        self.setup_workspace("empty")
        transport = FakeNiboTransport()
        self.app.host_transport = transport
        state = self.app.dispatch("connector.install", {
            "connector_id": "nibo.finance", "label": "Nibo teste", "sample_size": 1, "company_id": "company-demo-01",
        })
        with self.assertRaises(AppError):
            self.app.dispatch("connector.test", {"id": state["instances"][0]["id"], "credential_id": ""})
        self.assertEqual(transport.calls, [])


if __name__ == "__main__":
    unittest.main()
