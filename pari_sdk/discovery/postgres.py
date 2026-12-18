"""Read-only PostgreSQL catalog discovery and bounded company coverage mapping.

This module only reads catalog metadata and existence markers. It never reads or
returns source rows. A host application must establish a read-only transaction
and provide an authorized connection.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Mapping, Protocol, Sequence


class Cursor(Protocol):
    description: Sequence[Any] | None

    def fetchall(self) -> Sequence[Any]: ...


class Connection(Protocol):
    def execute(self, query: str, params: Sequence[Any] = ()) -> Cursor: ...


class DiscoveryError(ValueError):
    """A safe, user-facing discovery failure without source details."""


@dataclass(frozen=True, slots=True)
class SchemaColumn:
    name: str
    data_type: str
    nullable: bool
    ordinal: int


@dataclass(frozen=True, slots=True)
class ForeignKey:
    name: str
    columns: tuple[str, ...]
    target_schema: str
    target_relation: str
    target_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IndexInfo:
    name: str
    columns: tuple[str, ...]
    unique: bool
    primary: bool
    valid: bool


@dataclass(frozen=True, slots=True)
class CatalogRelation:
    schema: str
    name: str
    kind: str
    comment: str | None
    columns: tuple[SchemaColumn, ...]
    primary_key: tuple[str, ...]
    foreign_keys: tuple[ForeignKey, ...]
    indexes: tuple[IndexInfo, ...]
    module_candidates: tuple[str, ...]
    company_key_candidates: tuple[str, ...]
    period_key_candidates: tuple[str, ...]

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class CatalogInventory:
    captured_at: str
    fingerprint: str
    relations: tuple[CatalogRelation, ...]
    database_name: str | None = None


@dataclass(frozen=True, slots=True)
class EligibleCompany:
    company_id: str
    external_id: str
    tax_id: str
    active: bool
    identity_verified: bool

    def __post_init__(self) -> None:
        if not self.company_id or not self.external_id or not self.tax_id:
            raise DiscoveryError("A identidade da empresa está incompleta.")


@dataclass(frozen=True, slots=True)
class CompanyCoverage:
    company_id: str
    relation: str
    module_candidates: tuple[str, ...]
    matching_columns: tuple[str, ...]
    has_records: bool
    status: str
    relationship_path: tuple[str, ...] = ()


RELATIONS_SQL = """
SELECT n.nspname AS schema_name, c.relname AS relation_name, c.relkind AS relation_kind,
       obj_description(c.oid, 'pg_class') AS comment
FROM pg_catalog.pg_class AS c
JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg_toast%%'
  AND pg_catalog.has_schema_privilege(current_user, n.oid, 'USAGE')
  AND pg_catalog.has_table_privilege(current_user, c.oid, 'SELECT')
ORDER BY n.nspname, c.relname
"""

COLUMNS_SQL = """
SELECT table_schema AS schema_name, table_name AS relation_name, column_name,
       data_type, is_nullable, ordinal_position
FROM information_schema.columns
WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY table_schema, table_name, ordinal_position
"""

CONSTRAINTS_SQL = """
SELECT ns.nspname AS schema_name, rel.relname AS relation_name,
       con.conname AS constraint_name, con.contype AS constraint_type,
       ARRAY(SELECT a.attname
             FROM unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
             JOIN pg_catalog.pg_attribute AS a
               ON a.attrelid = rel.oid AND a.attnum = k.attnum
             ORDER BY k.ord) AS source_columns,
       target_ns.nspname AS target_schema,
       target_rel.relname AS target_relation,
       ARRAY(SELECT a.attname
             FROM unnest(con.confkey) WITH ORDINALITY AS k(attnum, ord)
             JOIN pg_catalog.pg_attribute AS a
               ON a.attrelid = target_rel.oid AND a.attnum = k.attnum
             ORDER BY k.ord) AS target_columns
FROM pg_catalog.pg_constraint AS con
JOIN pg_catalog.pg_class AS rel ON rel.oid = con.conrelid
JOIN pg_catalog.pg_namespace AS ns ON ns.oid = rel.relnamespace
LEFT JOIN pg_catalog.pg_class AS target_rel ON target_rel.oid = con.confrelid
LEFT JOIN pg_catalog.pg_namespace AS target_ns ON target_ns.oid = target_rel.relnamespace
WHERE con.contype IN ('p', 'f')
  AND pg_catalog.has_table_privilege(current_user, rel.oid, 'SELECT')
ORDER BY ns.nspname, rel.relname, con.conname
"""

INDEXES_SQL = """
SELECT ns.nspname AS schema_name, rel.relname AS relation_name, index_rel.relname AS index_name,
       ind.indisunique AS is_unique, ind.indisprimary AS is_primary, ind.indisvalid AS is_valid,
       ARRAY(SELECT attr.attname
             FROM unnest(ind.indkey) WITH ORDINALITY AS key(attnum, ord)
             JOIN pg_catalog.pg_attribute AS attr
               ON attr.attrelid = rel.oid AND attr.attnum = key.attnum
             WHERE key.attnum > 0
             ORDER BY key.ord) AS columns
FROM pg_catalog.pg_index AS ind
JOIN pg_catalog.pg_class AS rel ON rel.oid = ind.indrelid
JOIN pg_catalog.pg_namespace AS ns ON ns.oid = rel.relnamespace
JOIN pg_catalog.pg_class AS index_rel ON index_rel.oid = ind.indexrelid
WHERE pg_catalog.has_table_privilege(current_user, rel.oid, 'SELECT')
ORDER BY ns.nspname, rel.relname, index_rel.relname
"""

_COMPANY_KEYS = {
    "companyid", "company_id", "idcompany", "id_company", "idempresa", "codempresa",
    "empresa_id", "empresa_codigo", "empresaid", "emp_id", "empcod", "companycode",
    "company_code", "cnpj", "taxid", "tax_id", "cpf_cnpj",
}
_PERIOD_KEYS = {
    "date", "dateentry", "entrydate", "entry_date", "issuedat", "issue_date", "competence", "period",
    "periodo", "competencia", "dtlancamento", "dtemissao", "data", "dataemissao",
}
_MODULE_TERMS = {
    "accounting": {"accounting", "account", "ledger", "lancamento", "lancamentos", "balancete", "contabil", "contabeis", "plano_contas"},
    "fiscal": {"fiscal", "invoice", "invoices", "nfe", "nfse", "cte", "tax", "tributo", "tributos", "nota", "notas"},
    "payroll": {"payroll", "folha", "holerite", "salario", "salarios", "funcionario", "funcionarios", "employee", "employees", "ferias", "decimo", "13salario", "dp"},
    "suppliers": {"supplier", "suppliers", "fornecedor", "fornecedores", "vendor", "vendors"},
}


def _row_mappings(cursor: Cursor, rows: Sequence[Any]) -> list[Mapping[str, Any]]:
    if not rows:
        return []
    if isinstance(rows[0], Mapping):
        return list(rows)
    description = cursor.description
    if not description:
        raise DiscoveryError("A fonte retornou metadados sem nomes de colunas.")
    names = [column.name if getattr(column, "name", None) else column[0] for column in description]
    return [dict(zip(names, row, strict=True)) for row in rows]


def _fetch(connection: Connection, query: str) -> list[Mapping[str, Any]]:
    cursor = connection.execute(query)
    return _row_mappings(cursor, cursor.fetchall())


def _normalized_identifier(value: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", value.casefold())


def classify_modules(schema: str, relation: str, columns: Sequence[SchemaColumn]) -> tuple[str, ...]:
    identifiers = {_normalized_identifier(schema), _normalized_identifier(relation)}
    identifiers.update(_normalized_identifier(column.name) for column in columns)
    found = [module for module, terms in _MODULE_TERMS.items() if identifiers & terms]
    return tuple(sorted(found))


def _fingerprint(relations: Sequence[CatalogRelation]) -> str:
    canonical = json.dumps(
        [asdict(relation) for relation in relations], ensure_ascii=False, sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class PostgresCatalogScanner:
    """Enumerate every readable relation and its structural metadata."""

    def __init__(self, *, max_relations: int = 50000, max_columns: int = 1000000) -> None:
        if type(max_relations) is not int or not 1 <= max_relations <= 100000:
            raise ValueError("max_relations out of range")
        if type(max_columns) is not int or not 1 <= max_columns <= 1000000:
            raise ValueError("max_columns out of range")
        self.max_relations = max_relations
        self.max_columns = max_columns

    def scan(self, connection: Connection, *, database_name: str | None = None) -> CatalogInventory:
        relation_rows = _fetch(connection, RELATIONS_SQL)
        if len(relation_rows) > self.max_relations:
            raise DiscoveryError("O catálogo excedeu o limite configurado para descoberta.")
        column_rows = _fetch(connection, COLUMNS_SQL)
        if len(column_rows) > self.max_columns:
            raise DiscoveryError("O número de colunas excedeu o limite configurado.")
        constraint_rows = _fetch(connection, CONSTRAINTS_SQL)
        index_rows = _fetch(connection, INDEXES_SQL)

        columns_by_relation: dict[tuple[str, str], list[SchemaColumn]] = {}
        for row in column_rows:
            key = (str(row["schema_name"]), str(row["relation_name"]))
            columns_by_relation.setdefault(key, []).append(SchemaColumn(
                name=str(row["column_name"]), data_type=str(row["data_type"]),
                nullable=str(row["is_nullable"]).upper() == "YES",
                ordinal=int(row["ordinal_position"]),
            ))

        keys_by_relation: dict[tuple[str, str], list[str]] = {}
        foreign_by_relation: dict[tuple[str, str], list[ForeignKey]] = {}
        indexes_by_relation: dict[tuple[str, str], list[IndexInfo]] = {}
        for row in constraint_rows:
            key = (str(row["schema_name"]), str(row["relation_name"]))
            source_columns = tuple(str(x) for x in row["source_columns"] or ())
            if row["constraint_type"] == "p":
                keys_by_relation[key] = source_columns
            elif row["constraint_type"] == "f":
                foreign_by_relation.setdefault(key, []).append(ForeignKey(
                    name=str(row["constraint_name"]), columns=source_columns,
                    target_schema=str(row["target_schema"]), target_relation=str(row["target_relation"]),
                    target_columns=tuple(str(x) for x in row["target_columns"] or ()),
                ))
        for row in index_rows:
            key = (str(row["schema_name"]), str(row["relation_name"]))
            indexes_by_relation.setdefault(key, []).append(IndexInfo(
                name=str(row["index_name"]),
                columns=tuple(str(column) for column in row["columns"] or ()),
                unique=bool(row["is_unique"]), primary=bool(row["is_primary"]), valid=bool(row["is_valid"]),
            ))

        relations: list[CatalogRelation] = []
        for row in relation_rows:
            schema, name = str(row["schema_name"]), str(row["relation_name"])
            columns = tuple(columns_by_relation.get((schema, name), ()))
            company_keys = tuple(sorted(column.name for column in columns if _normalized_identifier(column.name) in _COMPANY_KEYS))
            period_keys = tuple(sorted(column.name for column in columns if _normalized_identifier(column.name) in _PERIOD_KEYS))
            relations.append(CatalogRelation(
                schema=schema, name=name, kind=str(row["relation_kind"]),
                comment=str(row["comment"]) if row.get("comment") is not None else None,
                columns=columns, primary_key=tuple(keys_by_relation.get((schema, name), ())),
                foreign_keys=tuple(foreign_by_relation.get((schema, name), ())),
                indexes=tuple(indexes_by_relation.get((schema, name), ())),
                module_candidates=classify_modules(schema, name, columns),
                company_key_candidates=company_keys, period_key_candidates=period_keys,
            ))

        result = tuple(relations)
        return CatalogInventory(
            captured_at=datetime.now(timezone.utc).isoformat(),
            fingerprint=hashlib.sha256(
                f"{database_name or ''}:{_fingerprint(result)}".encode("utf-8")
            ).hexdigest(),
            relations=result, database_name=database_name,
        )


def quote_identifier(identifier: str) -> str:
    if not isinstance(identifier, str) or not identifier or "\x00" in identifier:
        raise DiscoveryError("Identificador SQL inválido.")
    return '"' + identifier.replace('"', '""') + '"'


def _matching_values(company: EligibleCompany, column: SchemaColumn) -> tuple[object, ...]:
    normalized = _normalized_identifier(column.name)
    tax_id = re.sub(r"\D", "", company.tax_id)
    if normalized in {"cnpj", "taxid", "tax_id", "cpf_cnpj"}:
        if len(tax_id) == 14:
            formatted = f"{tax_id[:2]}.{tax_id[2:5]}.{tax_id[5:8]}/{tax_id[8:12]}-{tax_id[12:]}"
        else:
            formatted = f"{tax_id[:3]}.{tax_id[3:6]}.{tax_id[6:9]}-{tax_id[9:]}"
        return tuple(dict.fromkeys((tax_id, formatted)))
    value: object = company.external_id
    if column.data_type.casefold() in {"smallint", "integer", "bigint"} and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    return (value,)


def map_company_coverage(
    connection: Connection,
    inventory: CatalogInventory,
    companies: Sequence[EligibleCompany],
    *,
    max_checks: int = 5000,
) -> tuple[CompanyCoverage, ...]:
    """Map table presence without returning any source records.

    Only companies with current verified active eligibility are queried. Values
    are parameterized and metadata-derived identifiers are quoted.
    """
    if type(max_checks) is not int or not 1 <= max_checks <= 100000:
        raise ValueError("max_checks out of range")
    eligible = [company for company in companies if company.active and company.identity_verified]
    company_ids = [company.company_id for company in eligible]
    tax_ids = [re.sub(r"\D", "", company.tax_id) for company in eligible]
    if len(company_ids) != len(set(company_ids)) or len(tax_ids) != len(set(tax_ids)):
        raise DiscoveryError("Eligible companies are duplicated or ambiguous.")
    if any(len(tax_id) not in {11, 14} for tax_id in tax_ids):
        raise DiscoveryError("Eligible tax identity has an unsupported format.")
    checks = sum(len(relation.company_key_candidates) for relation in inventory.relations) * len(eligible)
    if checks > max_checks:
        raise DiscoveryError("O mapeamento excedeu o limite de verificações configurado.")
    results: list[CompanyCoverage] = []
    relations_by_name = {relation.qualified_name: relation for relation in inventory.relations}
    adjacency: dict[str, set[str]] = {name: set() for name in relations_by_name}
    for relation in inventory.relations:
        source = relation.qualified_name
        for foreign_key in relation.foreign_keys:
            target = f"{foreign_key.target_schema}.{foreign_key.target_relation}"
            if target in relations_by_name:
                adjacency[source].add(target)
                adjacency[target].add(source)
    for company in eligible:
        direct_matches: dict[str, list[str]] = {}
        for relation in inventory.relations:
            columns_by_name = {column.name: column for column in relation.columns}
            for column in relation.company_key_candidates:
                values = _matching_values(company, columns_by_name[column])
                placeholders = ", ".join("%s" for _ in values)
                query = (
                    "SELECT EXISTS (SELECT 1 FROM "
                    f"{quote_identifier(relation.schema)}.{quote_identifier(relation.name)} "
                    f"WHERE {quote_identifier(column)} IN ({placeholders}) LIMIT 1) AS present"
                )
                cursor = connection.execute(query, values)
                rows = _row_mappings(cursor, cursor.fetchall())
                if rows and bool(rows[0].get("present")):
                    direct_matches.setdefault(relation.qualified_name, []).append(column)
        for relation_name, matched in direct_matches.items():
            relation = relations_by_name[relation_name]
            results.append(CompanyCoverage(
                company_id=company.company_id,
                relation=relation.qualified_name,
                module_candidates=relation.module_candidates,
                matching_columns=tuple(sorted(set(matched))), has_records=True, status="direct_match",
                relationship_path=(relation.qualified_name,),
            ))

        # Foreign keys reveal additional possible locations without reading rows.
        # These are explicitly candidates until an authorized scoped query confirms them.
        visited = set(direct_matches)
        queue = [(name, (name,)) for name in sorted(direct_matches)]
        while queue:
            current, path = queue.pop(0)
            for neighbor in sorted(adjacency[current] - visited):
                visited.add(neighbor)
                next_path = path + (neighbor,)
                queue.append((neighbor, next_path))
                relation = relations_by_name[neighbor]
                results.append(CompanyCoverage(
                    company_id=company.company_id,
                    relation=neighbor,
                    module_candidates=relation.module_candidates,
                    matching_columns=(), has_records=False, status="related_candidate",
                    relationship_path=next_path,
                ))
    return tuple(results)
