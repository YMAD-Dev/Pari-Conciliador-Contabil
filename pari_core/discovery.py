"""Private, versioned persistence for source discovery context."""

from __future__ import annotations

from dataclasses import asdict
import json
import sqlite3
from typing import Sequence
from uuid import uuid4

from pari_sdk.discovery.postgres import (
    CatalogInventory,
    CompanyCoverage,
    EligibleCompany,
    PostgresCatalogScanner,
    map_company_coverage,
)
from .postgres import PostgresConnectionConfig, connect_read_only


class DiscoveryContextStore:
    """Store schema metadata and company coverage in the local Pari database."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.executescript("""
          CREATE TABLE IF NOT EXISTS discovery_runs (
            id TEXT PRIMARY KEY,
            connector_instance_id TEXT NOT NULL,
            schema_fingerprint TEXT NOT NULL,
            captured_at TEXT NOT NULL,
            inventory_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
          );
          CREATE INDEX IF NOT EXISTS discovery_runs_connector
            ON discovery_runs(connector_instance_id, created_at DESC);
          CREATE TABLE IF NOT EXISTS discovery_company_context (
            run_id TEXT NOT NULL REFERENCES discovery_runs(id) ON DELETE CASCADE,
            company_id TEXT NOT NULL,
            eligibility_active INTEGER NOT NULL CHECK(eligibility_active IN (0,1)),
            identity_verified INTEGER NOT NULL CHECK(identity_verified IN (0,1)),
            mapping_status TEXT NOT NULL,
            coverage_json TEXT NOT NULL,
            PRIMARY KEY(run_id, company_id)
          );
        """)

    def save(
        self,
        connector_instance_id: str,
        inventory: CatalogInventory,
        companies: Sequence[EligibleCompany],
        coverage: Sequence[CompanyCoverage],
    ) -> str:
        if not connector_instance_id:
            raise ValueError("connector_instance_id is required")
        run_id = str(uuid4())
        inventory_json = json.dumps(asdict(inventory), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        by_company: dict[str, list[CompanyCoverage]] = {}
        for item in coverage:
            by_company.setdefault(item.company_id, []).append(item)

        self.connection.execute("BEGIN IMMEDIATE")
        try:
            self.connection.execute(
                "INSERT INTO discovery_runs(id,connector_instance_id,schema_fingerprint,captured_at,inventory_json) VALUES(?,?,?,?,?)",
                (run_id, connector_instance_id, inventory.fingerprint, inventory.captured_at, inventory_json),
            )
            for company in companies:
                eligible = company.active and company.identity_verified
                rows = by_company.get(company.company_id, [])
                status = "mapped" if eligible and rows else "no_candidate" if eligible else "not_eligible"
                encoded = json.dumps([asdict(row) for row in rows], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                self.connection.execute(
                    "INSERT INTO discovery_company_context(run_id,company_id,eligibility_active,identity_verified,mapping_status,coverage_json) VALUES(?,?,?,?,?,?)",
                    (run_id, company.company_id, int(company.active), int(company.identity_verified), status, encoded),
                )
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
        return run_id

    def latest(self, connector_instance_id: str, company_id: str | None = None) -> dict | None:
        if company_id is None:
            row = self.connection.execute(
                "SELECT id, schema_fingerprint, captured_at, inventory_json FROM discovery_runs "
                "WHERE connector_instance_id=? ORDER BY captured_at DESC, id DESC LIMIT 1",
                (connector_instance_id,),
            ).fetchone()
        else:
            row = self.connection.execute(
                "SELECT r.id, r.schema_fingerprint, r.captured_at, r.inventory_json, "
                "c.eligibility_active, c.identity_verified, c.mapping_status, c.coverage_json "
                "FROM discovery_runs AS r JOIN discovery_company_context AS c ON c.run_id=r.id "
                "WHERE r.connector_instance_id=? AND c.company_id=? "
                "ORDER BY r.captured_at DESC, r.id DESC LIMIT 1",
                (connector_instance_id, company_id),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["inventory"] = json.loads(result.pop("inventory_json"))
        if "coverage_json" in result:
            result["coverage"] = json.loads(result.pop("coverage_json"))
            result["eligibility_active"] = bool(result["eligibility_active"])
            result["identity_verified"] = bool(result["identity_verified"])
        return result


class AlterdataDiscoveryService:
    """Create an inventory and company map without exporting source records."""

    def __init__(self, store: DiscoveryContextStore, *, scanner: PostgresCatalogScanner | None = None,
                 max_company_checks: int = 5000) -> None:
        self.store = store
        self.scanner = scanner or PostgresCatalogScanner()
        self.max_company_checks = max_company_checks

    def discover(self, connector_instance_id: str, connection: object,
                 companies: Sequence[EligibleCompany]) -> str:
        inventory = self.scanner.scan(connection)
        eligible = [company for company in companies if company.active and company.identity_verified]
        coverage = map_company_coverage(
            connection, inventory, eligible, max_checks=self.max_company_checks,
        )
        return self.store.save(connector_instance_id, inventory, companies, coverage)

    def discover_postgres(self, connector_instance_id: str, config: PostgresConnectionConfig,
                          password: str, companies: Sequence[EligibleCompany]) -> str:
        """Run the same discovery through a TLS-verified read-only session."""
        with connect_read_only(config, password) as connection:
            return self.discover(connector_instance_id, connection, companies)
