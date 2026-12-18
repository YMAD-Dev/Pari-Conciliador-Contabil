import tempfile
import unittest
from pathlib import Path

from pari_core.local_app import AppError, LocalApplication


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


if __name__ == "__main__":
    unittest.main()
