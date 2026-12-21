from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from pari_models.accounting import (
    AccountingEntry, AccountingEntryComponent, Company, CustomerEligibility,
    EligibilityStatus, EntrySide, FiscalIdentity, ModelError, Money, Provenance, ValidationResult,
)
from pari_core.packages import MANIFEST_FIELDS, REQUIRED_GATES, PackageError, create_package, safe_relative_path, verify_package
from pari_core.validation import eligible_companies, validate_bank_balance, validate_entry
from pari_sdk.contracts import ConnectorContext, ConnectorError, SyncPage
from pari_sdk.contracts import CredentialRef
from pari_sdk.adapters.nibo import NIBO_CAPABILITY, NiboFinancialConnector
from pari_sdk.manifest import FIELDS, ConnectorManifest, ConnectorRegistry
from pari_sdk.validation import require_permission, validate_eligibility_response, validate_sync_page

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def provenance() -> Provenance:
    return Provenance(connector_id="synthetic", instance_id="instance-demo", external_id="00001",
                      source_document_id="source-demo", locator="linha 1", sha256="a" * 64, observed_at=NOW)


def company() -> Company:
    return Company(id="company-demo", organization_id="org-demo", company_id="company-demo", provenance=(provenance(),),
                   name="Empresa sintética", fiscal_identity=FiscalIdentity(country="ZZ", scheme="demo", value="000001", verified=True))


def entry() -> AccountingEntry:
    return AccountingEntry(id="entry-demo", organization_id="org-demo", company_id="company-demo", provenance=(provenance(),),
                           posting_date=date(2026, 1, 1), accrual_period="2026-01", bank_transaction_ids=("bank-event",),
                           components=(AccountingEntryComponent(account_id="bank", side=EntrySide.DEBIT,
                                       amount=Money(minor_units=10000), evidence_ids=("evidence-demo",)),
                                       AccountingEntryComponent(account_id="income", side=EntrySide.CREDIT,
                                       amount=Money(minor_units=10000), evidence_ids=("evidence-demo",))))


def decision() -> CustomerEligibility:
    return CustomerEligibility(fiscal_identity=company().fiscal_identity, status=EligibilityStatus.ACTIVE,
                               provider_id="eligibility-demo", checked_at=NOW, valid_until=NOW + timedelta(days=1))


def manifest() -> dict:
    return {"schema_version": "1.0.0", "id": "demo.connector", "name": "Conector sintético", "version": "1.0.0",
            "author": "Demonstração", "license": "Apache-2.0", "sdk_major": 1, "category": "accounting",
            "entry_point": "demo:Connector", "capabilities": ["accounting.read"],
            "configuration_schema": {"type": "object", "additionalProperties": False, "properties": {}},
            "authentication": [], "required_permissions": ["accounting.read"], "dependencies": [],
            "integrity": {"algorithm": "sha256", "digest": "b" * 64}, "distribution": "public"}


def context(instance: str = "instance-demo") -> ConnectorContext:
    return ConnectorContext(organization_id="org-demo", company_ids=frozenset({"company-demo"}),
                            instance_id=instance, granted_permissions=frozenset({"accounting.read"}))


class ModelsTest(unittest.TestCase):
    def test_versioned_schemas_have_the_runtime_required_fields(self):
        schemas = Path(__file__).resolve().parents[1] / "schemas"
        pairs = (("connector-manifest.v1.schema.json", FIELDS), ("reconciliation-package.v1.schema.json", MANIFEST_FIELDS))
        for name, required in pairs:
            data = json.loads((schemas / name).read_text(encoding="utf-8"))
            self.assertEqual(set(data["required"]), required)
            self.assertIs(data["additionalProperties"], False)
        self.assertEqual(len(json.loads((schemas / "canonical-models.v1.schema.json").read_text(encoding="utf-8"))["$defs"]), 33)

    def test_money_rejects_float_bool_and_string(self):
        for value in (1.1, True, "100"):
            with self.subTest(value=value), self.assertRaises(ModelError):
                Money(minor_units=value)

    def test_requires_provenance(self):
        with self.assertRaises(ModelError):
            replace(company(), provenance=())

    def test_provenance_requires_timezone_and_hash(self):
        for changes in ({"sha256": "bad"}, {"observed_at": datetime(2026, 1, 1)}):
            with self.assertRaises(ModelError):
                replace(provenance(), **changes)

    def test_simple_and_compound_entries(self):
        original = entry()
        self.assertEqual(validate_entry(original).status, "PASS")
        smaller = replace(original.components[1], amount=Money(minor_units=5000))
        compound = replace(original, components=(original.components[0], smaller, smaller))
        self.assertEqual(validate_entry(compound).status, "PASS")

    def test_unbalanced_and_mixed_currency_fail(self):
        original = entry()
        for amount in (Money(minor_units=9999), Money(minor_units=10000, currency="USD")):
            invalid = replace(original, components=(original.components[0], replace(original.components[1], amount=amount)))
            self.assertEqual(validate_entry(invalid).status, "FAIL")

    def test_bank_fact_must_not_repeat_in_entry(self):
        self.assertEqual(validate_entry(replace(entry(), bank_transaction_ids=("same", "same"))).status, "FAIL")

    def test_bank_balance_requires_explicit_opening(self):
        self.assertFalse(validate_bank_balance(None, (), Money(minor_units=0)))
        self.assertTrue(validate_bank_balance(Money(minor_units=100), (Money(minor_units=-25),), Money(minor_units=75)))
        self.assertFalse(validate_bank_balance(Money(minor_units=100), (Money(minor_units=-25),), Money(minor_units=74)))


class EligibilityTest(unittest.TestCase):
    def result(self, decisions, companies=None, now=NOW):
        return eligible_companies(companies or (company(),), tuple(decisions), provider_id="eligibility-demo", now=now)

    def test_active_preserves_original_identifiers(self):
        self.assertEqual(self.result([decision()])[0].provenance[0].external_id, "00001")

    def test_missing_expired_inactive_unknown_duplicate_wrong_provider_block(self):
        active = decision()
        for decisions in ([], [replace(active, status=EligibilityStatus.INACTIVE)],
                          [replace(active, status=EligibilityStatus.UNKNOWN)], [active, active],
                          [replace(active, provider_id="other")]):
            with self.subTest(decisions=decisions):
                self.assertEqual(self.result(decisions), ())
        self.assertEqual(self.result([active], now=active.valid_until), ())

    def test_unverified_and_mismatched_fiscal_identity_block(self):
        for identity in (replace(company().fiscal_identity, verified=False), replace(company().fiscal_identity, value="different")):
            self.assertEqual(self.result([replace(decision(), fiscal_identity=identity)]), ())
        self.assertEqual(self.result([decision()], companies=(replace(company(), fiscal_identity=replace(company().fiscal_identity, verified=False)),)), ())


class SdkTest(unittest.TestCase):
    def test_connector_permissions_are_explicit(self):
        require_permission(context(), "accounting.read")
        for permission in ("accounting.write", "", "accounting.read "):
            with self.subTest(permission=permission), self.assertRaises(ConnectorError):
                require_permission(context(), permission)

    def test_eligibility_response_is_complete_fresh_unique_and_provider_scoped(self):
        identity = company().fiscal_identity
        valid = validate_eligibility_response((decision(),), (identity,), provider_id="eligibility-demo", now=NOW)
        self.assertEqual(valid, (decision(),))
        invalid = (
            ((decision(), decision()), (identity,), "eligibility-demo", NOW),
            ((replace(decision(), provider_id="other"),), (identity,), "eligibility-demo", NOW),
            ((replace(decision(), checked_at=NOW - timedelta(hours=1), valid_until=NOW),), (identity,), "eligibility-demo", NOW),
            ((decision(),), (identity, replace(identity)), "eligibility-demo", NOW),
            ((), (identity,), "eligibility-demo", NOW),
            ((decision(),), (identity,), "eligibility-demo", datetime(2026, 1, 1)),
        )
        for decisions, identities, provider_id, now in invalid:
            with self.subTest(decisions=decisions, identities=identities, now=now), self.assertRaises(ConnectorError):
                validate_eligibility_response(decisions, identities, provider_id=provider_id, now=now)


class NiboConnectorTest(unittest.TestCase):
    class Transport:
        def __init__(self, pages):
            self.pages = list(pages)
            self.calls = []

        def get_json(self, context, **request):
            self.calls.append((context, request))
            if not self.pages:
                return {"items": []}
            page = self.pages.pop(0)
            if isinstance(page, Exception):
                raise page
            return page

    def context(self, **changes):
        base = ConnectorContext(
            organization_id="org-demo", company_ids=frozenset({"company-demo"}),
            instance_id="nibo-instance", granted_permissions=frozenset({"financial.read"}),
            credential_refs=(CredentialRef(id="nibo-api-credential"),),
        )
        return replace(base, **changes)

    def record(self, **changes):
        return {"scheduleId": "schedule-001", "type": "Debit", "dueDate": "2026-01-31", "value": 123.45} | changes

    def test_nibo_pages_normalize_titles_without_receiving_secret(self):
        transport = self.Transport([
            {"items": [self.record(), self.record(scheduleId="schedule-002", type="Credit")]},
            {"items": [self.record(scheduleId="schedule-003")]},
        ])
        connector = NiboFinancialConnector(transport, page_size=2)
        first = connector.synchronize(self.context(), capability=NIBO_CAPABILITY, cursor=None)
        second = connector.synchronize(self.context(), capability=NIBO_CAPABILITY, cursor=first.next_cursor)
        self.assertEqual(first.next_cursor, "2")
        self.assertIsNone(second.next_cursor)
        self.assertEqual(first.records[0].amount.minor_units, 12345)
        self.assertEqual(first.records[0].direction, "payable")
        self.assertEqual(first.records[1].direction, "receivable")
        self.assertEqual(first.records[0].provenance[0].external_id, "schedule-001")
        call_context, request = transport.calls[0]
        self.assertEqual(call_context.credential_refs, (CredentialRef(id="nibo-api-credential"),))
        self.assertEqual(request["credential_header"], "ApiToken")
        self.assertEqual(request["origin"], "https://api.nibo.com.br")
        self.assertEqual(request["path"], "/empresas/v1/schedules")
        self.assertEqual(request["query"], {"$orderby": "dueDate", "$skip": "0", "$top": "2"})
        self.assertNotIn("secret-value", repr(request))
        self.assertEqual(transport.calls[1][1]["query"]["$skip"], "2")

    def test_permissions_company_scope_and_capability_fail_closed(self):
        transport = self.Transport([])
        connector = NiboFinancialConnector(transport)
        with self.assertRaises(ConnectorError):
            connector.synchronize(replace(self.context(), granted_permissions=frozenset()), capability=NIBO_CAPABILITY, cursor=None)
        with self.assertRaises(ConnectorError):
            connector.synchronize(self.context(), capability="financial.write", cursor=None)
        with self.assertRaises(ConnectorError):
            connector.synchronize(replace(self.context(), company_ids=frozenset()), capability=NIBO_CAPABILITY, cursor=None)
        with self.assertRaises(ConnectorError):
            connector.synchronize(self.context(), capability=NIBO_CAPABILITY, cursor="-1")
        self.assertEqual(transport.calls, [])

    def test_duplicate_upstream_identifiers_block_the_page(self):
        duplicate = self.record()
        connector = NiboFinancialConnector(self.Transport([{"items": [duplicate, duplicate]}]), page_size=2)
        with self.assertRaises(ConnectorError) as caught:
            connector.synchronize(self.context(), capability=NIBO_CAPABILITY, cursor=None)
        self.assertEqual(caught.exception.code, "DUPLICATE_UPSTREAM_RECORD")

    def test_normalization_rejects_ambiguous_amounts_and_malformed_source(self):
        connector = NiboFinancialConnector(self.Transport([]))
        context = self.context()
        for changes in ({"value": 1.005}, {"value": True}, {"value": 0},
                        {"type": "unknown"}, {"dueDate": "31/01/2026"}, {"scheduleId": ""}):
            with self.subTest(changes=changes), self.assertRaises(ConnectorError):
                connector.normalize(self.record(**changes), context)

    def test_upstream_errors_are_sanitized(self):
        connector = NiboFinancialConnector(self.Transport([RuntimeError("token=do-not-leak")]))
        with self.assertRaises(ConnectorError) as caught:
            connector.health(self.context())
        self.assertEqual(caught.exception.code, "UPSTREAM_UNAVAILABLE")
        self.assertNotIn("do-not-leak", str(caught.exception))

    def test_page_size_is_capped_by_documented_api_limit(self):
        for page_size in (0, 501, True):
            with self.subTest(page_size=page_size), self.assertRaises(ValueError):
                NiboFinancialConnector(self.Transport([]), page_size=page_size)

    def test_normalized_contract_scope_and_instance(self):
        valid = SyncPage(records=(company(),), next_cursor=None)
        self.assertIs(validate_sync_page(valid, context()), valid)
        for record in (replace(company(), organization_id="other"), replace(company(), company_id="other"),
                       replace(company(), provenance=(replace(provenance(), instance_id="other"),)),
                       replace(company(), name=123)):
            with self.assertRaises(ConnectorError):
                validate_sync_page(SyncPage(records=(record,), next_cursor=None), context())

    def test_incompatible_sync_version_rejected(self):
        with self.assertRaises(ConnectorError):
            validate_sync_page(SyncPage(records=(company(),), next_cursor=None, schema_version="2.0.0"), context())

    def test_manifest_and_capability_discovery(self):
        registry = ConnectorRegistry()
        registry.register(ConnectorManifest.parse(manifest()), context())
        registry.require_capability("instance-demo", "accounting.read")
        with self.assertRaises(ConnectorError):
            registry.require_capability("instance-demo", "accounting.write")

    def test_incompatible_and_unknown_manifest_fields_rejected(self):
        for updates in ({"sdk_major": 2}, {"sdk_major": True}, {"surprise": True}, {"version": "latest"},
                        {"entry_point": "../bad"}, {"distribution": {}}, {"integrity": {"algorithm": "md5", "digest": "b" * 64}}):
            with self.subTest(updates=updates), self.assertRaises((ConnectorError, ModelError)):
                ConnectorManifest.parse(manifest() | updates)

    def test_permission_required_and_duplicate_instance_rejected(self):
        registry = ConnectorRegistry()
        parsed = ConnectorManifest.parse(manifest())
        with self.assertRaises(ConnectorError):
            registry.register(parsed, replace(context(), granted_permissions=frozenset()))
        registry.register(parsed, context())
        with self.assertRaises(ConnectorError):
            registry.register(parsed, context())

    def test_private_connector_not_in_public_catalog_and_multiple_instances(self):
        registry = ConnectorRegistry()
        registry.register(ConnectorManifest.parse(manifest() | {"distribution": "private"}), context())
        self.assertEqual(registry.catalog(), ())
        registry.register(ConnectorManifest.parse(manifest()), context("instance-second"))
        self.assertEqual(len(registry.catalog()), 1)


class PackageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.destination = Path(self.temp.name)
        self.gates = tuple(ValidationResult(rule_id=k, status="PASS", evidence_ids=("evidence-demo",), message="Sintético")
                           for k in sorted(REQUIRED_GATES))

    def create(self, **updates):
        params = dict(package_id="package-demo", reconciliation_id="reconciliation-demo", company_id="company-demo",
                      fiscal_period="2026-01", revision=1, artifacts={"Dados/entries.json": b'{"synthetic": true}'}, validations=self.gates)
        return create_package(self.destination, **(params | updates))

    def test_roundtrip_without_original_database(self):
        root = self.create()
        self.assertEqual(verify_package(root)["company_id"], "company-demo")

    def test_existing_package_never_overwritten(self):
        self.create()
        with self.assertRaises(FileExistsError):
            self.create()

    def test_missing_pending_failed_and_evidenceless_gates_block(self):
        for gates in ((), self.gates[:-1], (replace(self.gates[0], status="FAIL"), *self.gates[1:]),
                      (replace(self.gates[0], status="PENDING"), *self.gates[1:]),
                      (replace(self.gates[0], evidence_ids=()), *self.gates[1:])):
            with self.assertRaises(PackageError):
                self.create(validations=gates)

    def test_unsafe_paths_and_credential_extensions_rejected(self):
        for value in ("../x.json", "/x.json", "C:/x.json", "x\\y.json", "x/../y.json", "CON.txt",
                      "x/NUL.json", "x./y.json", "x//y.json", "manifest.json", "certificate.pfx", "token.key", ".env"):
            with self.subTest(path=value), self.assertRaises(PackageError):
                safe_relative_path(value)

    def test_case_and_unicode_path_collisions_block(self):
        for files in ({"A.json": b"1", "a.json": b"2"}, {"caf\u00e9.json": b"1", "cafe\u0301.json": b"2"}):
            with self.assertRaises(PackageError):
                self.create(artifacts=files)

    def test_credential_markers_block(self):
        with self.assertRaises(PackageError):
            self.create(artifacts={"Dados/secrets.json": b'{"access_token": "synthetic-value"}'})

    def test_tampered_content_blocked(self):
        root = self.create()
        (root / "Dados/entries.json").write_bytes(b"{}")
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_missing_file_blocked(self):
        root = self.create()
        (root / "Dados/entries.json").unlink()
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_unlisted_file_blocked(self):
        root = self.create()
        (root / "extra.json").write_text("{}")
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_manifest_cannot_escape_package(self):
        root = self.create()
        path = root / "manifest.json"
        data = json.loads(path.read_text())
        data["files"][0]["path"] = "../outside.json"
        path.write_text(json.dumps(data))
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_unsupported_package_version_and_empty_inventory_block(self):
        root = self.create()
        path = root / "manifest.json"
        data = json.loads(path.read_text())
        for changes in ({"schema_version": "2.0.0"}, {"files": []}, {"validations": []}):
            path.write_text(json.dumps(data | changes))
            with self.assertRaises(PackageError):
                verify_package(root)

    def test_json_duplicate_keys_block(self):
        root = self.create()
        path = root / "manifest.json"
        path.write_text('{"schema_version":"1.0.0", "schema_version":"2.0.0"}')
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_hardlinked_artifact_blocked(self):
        root = self.create()
        linked = self.destination / "linked.json"
        linked.hardlink_to(root / "Dados/entries.json")
        with self.assertRaises(PackageError):
            verify_package(root)

    def test_delivery_is_independent_and_empty_means_not_delivered(self):
        self.assertEqual(verify_package(self.create())["delivery_status"], [])


if __name__ == "__main__":
    unittest.main()
