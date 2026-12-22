"""Deployment-owned source profiles and private company discovery context.

Profiles describe source identifiers; they never execute plugin code or SQL.
Unreviewed relationships remain candidates and cannot authorize content reads.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import hashlib
import re
import sqlite3
from uuid import uuid4

from pari_sdk.discovery.postgres import quote_identifier
from pari_models.accounting import CustomerEligibility, FiscalIdentity, EligibilityStatus
from pari_sdk.validation import validate_eligibility_response
from .postgres import PostgresConnectionConfig, connect_read_only


class SourceContextError(ValueError):
    pass


def normalize_tax_id(value: object) -> str:
    return re.sub(r"[. /-]", "", str(value or "")).strip()


def valid_tax_id(value: str) -> bool:
    if not value.isascii() or not value.isdigit() or len(set(value)) == 1:
        return False
    if len(value) == 14:
        weights = ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    elif len(value) == 11:
        weights = (list(range(10, 1, -1)), list(range(11, 1, -1)))
    else:
        return False
    for index, sequence in enumerate(weights, len(value) - 2):
        mod = sum(int(digit) * weight for digit, weight in zip(value, sequence)) % 11
        if int(value[index]) != (0 if mod < 2 else 11 - mod):
            return False
    return True


def parse_profile(raw: object) -> dict:
    keys = {"version", "database", "reviewed_at", "directory", "schema_modules", "families", "shared", "suffix_width"}
    if not isinstance(raw, dict) or not keys <= set(raw) or set(raw) - keys - {"eligibility_provider", "linked", "dimensions", "family_links", "accounting_read"} or raw["version"] != 1:
        raise SourceContextError("Perfil de descoberta incompatível.")
    if not isinstance(raw["database"], str) or not raw["database"]:
        raise SourceContextError("O perfil precisa indicar o banco de origem.")
    try:
        reviewed = datetime.fromisoformat(raw["reviewed_at"])
        if reviewed.tzinfo is None or reviewed > datetime.now(timezone.utc):
            raise ValueError()
    except (ValueError, TypeError):
        raise SourceContextError("O perfil precisa de revisão datada.") from None
    directory = raw["directory"]
    if not isinstance(directory, dict) or set(directory) != {"schema", "relation", "code", "name", "tax_id"}:
        raise SourceContextError("Defina os campos do diretório de empresas.")
    for value in directory.values():
        quote_identifier(value)
    if type(raw["suffix_width"]) is not int or not 1 <= raw["suffix_width"] <= 10:
        raise SourceContextError("Formato do código de empresa inválido.")
    for key in ("schema_modules", "families", "shared"):
        if not isinstance(raw[key], dict) or len(raw[key]) > 5000:
            raise SourceContextError("Regras de descoberta inválidas.")
    for schema, module in raw["schema_modules"].items():
        quote_identifier(schema)
        if not isinstance(module, str) or not module or len(module) > 80:
            raise SourceContextError("Módulo inválido.")
    for key, entity in raw["families"].items():
        if not isinstance(key, str) or "." not in key or not isinstance(entity, str) or not entity:
            raise SourceContextError("Família de tabelas inválida.")
    for key, rule in raw["shared"].items():
        if not isinstance(key, str) or "." not in key or not isinstance(rule, dict) or set(rule) != {"company_column", "entity"}:
            raise SourceContextError("Regra de escopo compartilhado inválida.")
        quote_identifier(rule["company_column"])
        if not isinstance(rule["entity"], str) or not rule["entity"]:
            raise SourceContextError("Entidade inválida.")
    linked = raw.get('linked', {})
    if not isinstance(linked, dict) or len(linked) > 100:
        raise SourceContextError('Regras de vinculo invalidas.')
    for target, rule in linked.items():
        if not isinstance(target, str) or len(target.split('.')) != 2 or not isinstance(rule, dict) or set(rule) != {'entity', 'source_relation', 'source_company_column', 'source_key', 'target_key'}:
            raise SourceContextError('Regra de vinculo invalida.')
        source = rule['source_relation']
        if not isinstance(source, str) or len(source.split('.')) != 2 or source == target:
            raise SourceContextError('Origem de vinculo invalida.')
        for value in [*target.split('.'), *source.split('.'), rule['source_company_column'], rule['source_key'], rule['target_key']]:
            quote_identifier(value)
        if not isinstance(rule['entity'], str) or not rule['entity'] or len(rule['entity']) > 80:
            raise SourceContextError('Entidade vinculada invalida.')
        if raw['shared'].get(source, {}).get('company_column') != rule['source_company_column']:
            raise SourceContextError('O vinculo exige uma origem com escopo de empresa revisado.')
    family_links = raw.get('family_links', {})
    if not isinstance(family_links, dict) or len(family_links) > 100:
        raise SourceContextError('Vinculos de familias invalidos.')
    for entity, rule in family_links.items():
        if not isinstance(entity, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,79}', entity) or not isinstance(rule, dict) or set(rule) != {'target_relation', 'source_family', 'source_key', 'target_key', 'source_filter'}:
            raise SourceContextError('Vinculo de familia invalido.')
        if not isinstance(rule['source_family'], str) or rule['source_family'] not in raw['families'] or len(rule['source_family'].split('.')) != 2:
            raise SourceContextError('O vinculo exige familia de origem revisada.')
        if not isinstance(rule['target_relation'], str) or len(rule['target_relation'].split('.')) != 2:
            raise SourceContextError('Destino de vinculo invalido.')
        for value in [*rule['source_family'].split('.'), *rule['target_relation'].split('.'), rule['source_key'], rule['target_key']]:
            quote_identifier(value)
        predicate = rule['source_filter']
        if not isinstance(predicate, dict) or set(predicate) != {'column', 'equals'} or not isinstance(predicate['equals'], str) or not 1 <= len(predicate['equals']) <= 40:
            raise SourceContextError('Filtro de vinculo invalido.')
        quote_identifier(predicate['column'])
    dimensions = raw.get('dimensions', {})
    if not isinstance(dimensions, dict) or len(dimensions) > 100:
        raise SourceContextError('Classificacoes de fonte invalidas.')
    entities = set(raw['families'].values()) | {r['entity'] for r in raw['shared'].values()} | {r['entity'] for r in linked.values()} | set(family_links)
    for entity, definitions in dimensions.items():
        if entity not in entities or not isinstance(definitions, dict) or not 1 <= len(definitions) <= 2:
            raise SourceContextError('A classificacao exige uma entidade de fonte revisada.')
        for name, definition in definitions.items():
            required = {'label', 'column', 'labels', 'evidence_sha256', 'notes'}
            if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,39}', name) or not isinstance(definition, dict) or not required <= set(definition) or set(definition) - required - {'mode'}:
                raise SourceContextError('Definicao de classificacao invalida.')
            if definition.get('mode', 'code') not in {'code', 'sign'}:
                raise SourceContextError('Modo de classificacao invalido.')
            quote_identifier(definition['column'])
            if not isinstance(definition['label'], str) or not 1 <= len(definition['label']) <= 80 or not isinstance(definition['notes'], str) or len(definition['notes']) > 1000:
                raise SourceContextError('Descricao de classificacao invalida.')
            labels = definition['labels']
            if not isinstance(labels, dict) or not 1 <= len(labels) <= 32 or any(not isinstance(k, str) or not 1 <= len(k) <= 40 or not isinstance(v, str) or not 1 <= len(v) <= 160 for k, v in labels.items()):
                raise SourceContextError('Codigos de classificacao invalidos.')
            if definition.get('mode') == 'sign' and set(labels) - {'negative', 'positive', 'zero'}:
                raise SourceContextError('Rotulos de sinal invalidos.')
            evidence = definition['evidence_sha256']
            if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8 or any(not isinstance(h, str) or not re.fullmatch(r'[a-f0-9]{64}', h) for h in evidence):
                raise SourceContextError('A classificacao precisa de evidencia rastreavel.')
    if 'accounting_read' in raw:
        from .accounting_source import validate_read_profile
        try:validate_read_profile(raw['accounting_read'],raw)
        except ValueError:raise SourceContextError('O perfil de leitura contábil precisa de revisão de campos, sinais e escopo.') from None
    return raw


class SourceContextService:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS source_mapping_profile_history (
            id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, profile_sha256 TEXT NOT NULL,
            imported_at TEXT NOT NULL, profile_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_mapping_profiles (
            instance_id TEXT PRIMARY KEY, profile_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_directory_snapshots (
            id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, observed_at TEXT NOT NULL, directory_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_eligibility_snapshots (
            id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, provider_id TEXT NOT NULL, observed_at TEXT NOT NULL,
            evidence_sha256 TEXT NOT NULL, decisions_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_eligibility (
            instance_id TEXT NOT NULL, external_id TEXT NOT NULL, tax_id TEXT NOT NULL,
            provider_id TEXT NOT NULL, status TEXT NOT NULL, checked_at TEXT NOT NULL,
            valid_until TEXT NOT NULL, evidence_sha256 TEXT NOT NULL,
            PRIMARY KEY(instance_id, external_id)
          );
          CREATE TABLE IF NOT EXISTS source_company_summaries (
            id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, external_id TEXT NOT NULL,
            checked_at TEXT NOT NULL, summary_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_company_maps (
            id TEXT PRIMARY KEY, instance_id TEXT NOT NULL, external_id TEXT NOT NULL,
            schema_fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, context_json TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS source_company_directory (
            instance_id TEXT NOT NULL, external_id TEXT NOT NULL,
            name TEXT NOT NULL, tax_id TEXT NOT NULL, identity_state TEXT NOT NULL,
            observed_at TEXT NOT NULL, PRIMARY KEY(instance_id, external_id)
          );
        """)

    def import_profile(self, instance_id: str, profile: object) -> None:
        parsed = parse_profile(profile)
        encoded = json.dumps(parsed, ensure_ascii=False, sort_keys=True)
        previous = self.db.execute('SELECT profile_json FROM source_mapping_profiles WHERE instance_id=?', (instance_id,)).fetchone()
        if previous is not None and json.dumps(json.loads(previous[0]), ensure_ascii=False, sort_keys=True) == encoded:
            return
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT INTO source_mapping_profile_history VALUES(?,?,?,?,?)',
                            (str(uuid4()), instance_id, hashlib.sha256(encoded.encode()).hexdigest(), datetime.now(timezone.utc).isoformat(), encoded))
            old_scope={k:v for k,v in json.loads(previous[0]).items() if k!='accounting_read'} if previous else None
            new_scope={k:v for k,v in parsed.items() if k!='accounting_read'}
            if old_scope!=new_scope:
                self.db.execute('DELETE FROM source_company_directory WHERE instance_id=?', (instance_id,))
                self.db.execute('DELETE FROM source_eligibility WHERE instance_id=?', (instance_id,))
            self.db.execute("INSERT INTO source_mapping_profiles VALUES(?,?) ON CONFLICT(instance_id) DO UPDATE SET profile_json=excluded.profile_json", (instance_id, encoded))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def profile(self, instance_id: str) -> dict:
        row = self.db.execute("SELECT profile_json FROM source_mapping_profiles WHERE instance_id=?", (instance_id,)).fetchone()
        if row is None:
            raise SourceContextError("Importe um perfil de descoberta revisado para esta instalação.")
        return parse_profile(json.loads(row[0]))

    def inventory(self, instance_id: str, database: str) -> dict:
        row = self.db.execute("SELECT inventory_json FROM discovery_runs WHERE connector_instance_id=? "
                              "AND json_extract(inventory_json, '$.database_name')=? ORDER BY captured_at DESC, id DESC LIMIT 1",
                              (instance_id, database)).fetchone()
        if row is None:
            raise SourceContextError("Execute a descoberta do catálogo antes de consultar empresas.")
        return json.loads(row[0])

    def sync_directory(self, instance_id: str, config: PostgresConnectionConfig, password: str) -> dict:
        profile = self.profile(instance_id)
        if config.database not in {None, profile["database"]}:
            raise SourceContextError("O banco configurado não corresponde ao perfil revisado.")
        inv = self.inventory(instance_id, profile["database"])
        directory = profile["directory"]
        relation = next((r for r in inv["relations"] if r["schema"] == directory["schema"] and r["name"] == directory["relation"]), None)
        if relation is None or not {directory[k] for k in ("code", "name", "tax_id")} <= {c["name"] for c in relation["columns"]}:
            raise SourceContextError("O diretório configurado não corresponde ao catálogo descoberto.")
        columns = ', '.join(quote_identifier(directory[k]) for k in ("code", "name", "tax_id"))
        query = f'SELECT {columns} FROM {quote_identifier(directory["schema"])}.{quote_identifier(directory["relation"])} ORDER BY {quote_identifier(directory["code"])} LIMIT 10001'
        from dataclasses import replace
        with connect_read_only(replace(config, database=profile["database"]), password) as connection:
            rows = connection.execute(query).fetchall()
        if len(rows) > 10000:
            raise SourceContextError("O diretório ultrapassa o limite de empresas desta versão.")
        normalized = [(str(code).strip(), str(name or '').strip(), normalize_tax_id(tax)) for code, name, tax in rows]
        if any(not code or not name for code, name, _ in normalized) or len({r[0] for r in normalized}) != len(normalized):
            raise SourceContextError("O diretório retornou empresas sem identificação ou com códigos duplicados.")
        counts = Counter(tax for _, _, tax in normalized if tax)
        captured = datetime.now(timezone.utc).isoformat()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('DELETE FROM source_company_directory WHERE instance_id=?', (instance_id,))
            for code, name, tax in normalized:
                state = 'unique_valid_format' if valid_tax_id(tax) and counts[tax] == 1 else 'ambiguous' if counts[tax] > 1 else 'invalid_or_missing'
                self.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)', (instance_id, code, name, tax, state, captured))
            self.db.execute('INSERT INTO source_directory_snapshots VALUES(?,?,?,?)', (str(uuid4()), instance_id, captured, json.dumps(normalized, ensure_ascii=False)))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return {"companies": len(normalized), "observed_at": captured, "eligibility": "PENDING_PROVIDER"}

    def companies(self, instance_id: str) -> list[dict]:
        rows = self.db.execute("SELECT external_id,name,tax_id,identity_state,observed_at FROM source_company_directory WHERE instance_id=? ORDER BY name,external_id", (instance_id,)).fetchall()
        decisions = {row['external_id']: dict(row) for row in self.db.execute("SELECT * FROM source_eligibility WHERE instance_id=?", (instance_id,)).fetchall()}
        result = []
        now = datetime.now(timezone.utc)
        for row in rows:
            company = dict(row)
            decision = decisions.get(company['external_id'])
            fresh = bool(decision and decision['tax_id'] == company['tax_id'] and
                         datetime.fromisoformat(decision['checked_at']) >= datetime.fromisoformat(company['observed_at']) and
                         datetime.fromisoformat(decision['checked_at']) <= now < datetime.fromisoformat(decision['valid_until']))
            status = decision['status'] if fresh else 'PENDING_PROVIDER' if decision is None else 'EXPIRED_OR_CHANGED'
            result.append({**company, 'eligible': company['identity_state'] == 'unique_valid_format' and status == 'active',
                           'eligibility': status, 'provider': decision['provider_id'] if fresh else None,
                           'valid_until': decision['valid_until'] if fresh else None})
        return result

    def apply_eligibility(self, instance_id: str, provider_id: str, decisions: tuple[CustomerEligibility, ...], evidence_sha256: str) -> dict:
        """Trusted provider entrypoint. Not exposed as a renderer/RPC import operation."""
        if self.profile(instance_id).get('eligibility_provider') != provider_id or not re.fullmatch(r'[0-9a-f]{64}', evidence_sha256):
            raise SourceContextError('O provedor nao corresponde ao perfil desta instalacao.')
        companies = [c for c in self.companies(instance_id) if c['identity_state'] == 'unique_valid_format']
        identities = tuple(FiscalIdentity(country='BR', scheme='CNPJ' if len(c['tax_id']) == 14 else 'CPF', value=c['tax_id'], verified=True) for c in companies)
        validated = validate_eligibility_response(decisions, identities, provider_id=provider_id, now=datetime.now(timezone.utc))
        indexed = {d.fiscal_identity.value: d for d in validated}
        if any(indexed[c['tax_id']].checked_at < datetime.fromisoformat(c['observed_at']) for c in companies):
            raise SourceContextError('A elegibilidade precisa ser confirmada apos a atualizacao do diretorio.')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            serialized = [{'tax_id': d.fiscal_identity.value, 'status': d.status.value, 'checked_at': d.checked_at.isoformat(), 'valid_until': d.valid_until.isoformat()} for d in validated]
            self.db.execute('INSERT INTO source_eligibility_snapshots VALUES(?,?,?,?,?,?)', (str(uuid4()), instance_id, provider_id, datetime.now(timezone.utc).isoformat(), evidence_sha256, json.dumps(serialized)))
            self.db.execute('DELETE FROM source_eligibility WHERE instance_id=?', (instance_id,))
            for c in companies:
                d = indexed[c['tax_id']]
                self.db.execute('INSERT INTO source_eligibility VALUES(?,?,?,?,?,?,?,?)', (instance_id, c['external_id'], c['tax_id'], provider_id,
                                d.status.value, d.checked_at.isoformat(), d.valid_until.isoformat(), evidence_sha256))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return {'active': sum(d.status == EligibilityStatus.ACTIVE for d in validated), 'decisions': len(validated)}

    def apply_provider_snapshot(self, instance_id: str, payload: dict) -> dict:
        """Trusted host entrypoint; never exposed as a renderer operation."""
        rows = payload['records']
        if not isinstance(rows, list) or len(rows) > 12500:
            raise SourceContextError('Resposta de atividade invalida.')
        if any(not isinstance(r, dict) or set(r) != {'external_id', 'tax_id', 'active'}
               or not isinstance(r['external_id'], str) or len(r['external_id']) > 200
               or not isinstance(r['tax_id'], str) or len(r['tax_id']) > 30
               or type(r['active']) is not bool for r in rows):
            raise SourceContextError('Cadastro de atividade invalido.')
        if len({r['external_id'] for r in rows}) != len(rows):
            raise SourceContextError('O provedor retornou cadastros duplicados.')
        checked = datetime.fromisoformat(payload['checked_at'])
        expires = datetime.fromisoformat(payload['valid_until'])
        if checked.tzinfo is None or expires.tzinfo is None or not 0 < (expires - checked).total_seconds() <= 900:
            raise SourceContextError('Validade de atividade invalida.')
        counts = Counter(normalize_tax_id(r['tax_id']) for r in rows)
        indexed = {normalize_tax_id(r['tax_id']): r for r in rows}
        decisions = []
        for company in self.companies(instance_id):
            if company['identity_state'] != 'unique_valid_format':
                continue
            tax = company['tax_id']
            row = indexed.get(tax)
            active = bool(row and counts[tax] == 1 and row['active'])
            decisions.append(CustomerEligibility(
                fiscal_identity=FiscalIdentity(country='BR', scheme='CNPJ' if len(tax) == 14 else 'CPF', value=tax, verified=True),
                status=EligibilityStatus.ACTIVE if active else EligibilityStatus.UNKNOWN,
                provider_id=payload['provider_id'], checked_at=checked, valid_until=expires))
        return self.apply_eligibility(instance_id, payload['provider_id'], tuple(decisions), payload['evidence_sha256'])

    def company_context(self, instance_id: str, external_id: str, *, offset: int = 0) -> dict:
        if type(offset) is not int or offset < 0:
            raise SourceContextError("Pagina de fontes invalida.")
        company = next((c for c in self.companies(instance_id) if c['external_id'] == external_id), None)
        if company is None:
            raise SourceContextError("Empresa não localizada no diretório desta conexão.")
        profile = self.profile(instance_id)
        inventory = self.inventory(instance_id, profile['database'])
        indexed = {f"{r['schema']}.{r['name']}": r for r in inventory['relations']}
        width = profile['suffix_width']
        code = str(int(external_id)).zfill(width) if external_id.isascii() and external_id.isdigit() else None
        locations = []
        for relation in inventory['relations']:
            schema, name = relation['schema'], relation['name']
            qualified = f'{schema}.{name}'
            suffix = code and len(name) > width and name[-width:] == code
            family_key = f'{schema}.{name[:-width]}' if len(name) > width else ''
            if code and name[-width:].isdigit() and family_key in profile['families'] and name[-width:] != code:
                continue
            shared = profile['shared'].get(qualified)
            linked = profile.get('linked', {}).get(qualified)
            columns = {c['name']: c for c in relation['columns']}
            candidates = [c for c in columns if c.lower() in {'idempresa', 'cdempresa', 'company_id', 'company_code', 'nrcgc', 'cnpj', 'cpf_cnpj', 'tax_id', 'idempresafiscal'}]
            if not suffix and not shared and not linked and not candidates:
                continue
            family = f'{schema}.{name[:-width]}' if suffix else qualified
            scope = 'reviewed_suffix' if suffix and family in profile['families'] else 'reviewed_company_column' if shared and shared['company_column'] in columns else 'candidate_only'
            if linked:
                source_columns = {c['name'] for c in indexed.get(linked['source_relation'], {}).get('columns', [])}
                if linked['target_key'] in columns and {linked['source_company_column'], linked['source_key']} <= source_columns:
                    scope = 'reviewed_link'
            locations.append({
                'database': profile['database'], 'schema': schema, 'relation': name,
                'module': profile['schema_modules'].get(schema, 'unknown'),
                'entity': linked['entity'] if linked else profile['families'].get(family) if suffix else shared['entity'] if shared else None,
                'scope': scope, 'company_columns': [shared['company_column']] if shared else candidates,
                'period_columns': [c['name'] for c in relation['columns'] if c['data_type'] in {'date', 'timestamp without time zone', 'timestamp with time zone'}],
                'content_read': False, 'collection_allowed': bool(company['eligible'] and scope != 'candidate_only'),
                **({'link': linked} if linked else {}),
                'dimensions': profile.get('dimensions', {}).get(linked['entity'] if linked else profile['families'].get(family) if suffix else shared['entity'] if shared else None, {}),
            })
        if code and len(code) == width:
            for entity, rule in profile.get('family_links', {}).items():
                source_schema, prefix = rule['source_family'].split('.')
                source_name = prefix + code
                target_schema, target_name = rule['target_relation'].split('.')
                source = indexed.get(source_schema+'.'+source_name)
                target = indexed.get(rule['target_relation'])
                source_columns = {c['name'] for c in source['columns']} if source else set()
                target_columns = {c['name'] for c in target['columns']} if target else set()
                target_family = target_schema+'.'+target_name[:-width] if len(target_name) > width else ''
                other_company = target_family in profile['families'] and target_name[-width:].isascii() and target_name[-width:].isdigit() and target_name[-width:] != code
                valid = not other_company and {rule['source_key'], rule['source_filter']['column']} <= source_columns and rule['target_key'] in target_columns
                locations.append({'database': profile['database'], 'schema': target_schema, 'relation': target_name,
                    'module': profile['schema_modules'].get(target_schema, 'unknown'), 'entity': entity,
                    'scope': 'reviewed_family_link' if valid else 'candidate_only', 'company_columns': [],
                    'period_columns': [c['name'] for c in target['columns'] if c['data_type'] in {'date', 'timestamp without time zone', 'timestamp with time zone'}] if target else [],
                    'content_read': False, 'collection_allowed': bool(company['eligible'] and valid),
                    'dimensions': profile.get('dimensions', {}).get(entity, {}),
                    'link': {**rule, 'source_relation': source_schema+'.'+source_name}})
        context = {'company': company, 'schema_fingerprint': inventory['fingerprint'], 'profile_sha256': hashlib.sha256(json.dumps(profile, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), 'captured_at': inventory['captured_at'],
                   'locations': locations, 'collection_allowed': company['eligible'], 'reason': 'ELIGIBLE' if company['eligible'] else company['eligibility']}
        if offset == 0:
            self.db.execute('INSERT INTO source_company_maps VALUES(?,?,?,?,?,?)', (str(uuid4()), instance_id, external_id,
                            inventory['fingerprint'], datetime.now(timezone.utc).isoformat(), json.dumps(context, ensure_ascii=False)))
        return {**context, 'locations': locations[offset:offset + 200], 'total_locations': len(locations),
                'next_offset': offset + 200 if offset + 200 < len(locations) else None, 'offset': offset}


    def summarize_company(self, instance_id: str, external_id: str, config: PostgresConnectionConfig, password: str) -> dict:
        """Read aggregates only, gated by fresh eligibility and reviewed owner rules."""
        context = self.company_context(instance_id, external_id)
        if not context['company']['eligible']:
            raise SourceContextError('Empresa sem elegibilidade atual confirmada. Nenhuma consulta de conteudo foi executada.')
        profile = self.profile(instance_id)
        row = self.db.execute('SELECT context_json FROM source_company_maps WHERE instance_id=? AND external_id=? ORDER BY created_at DESC LIMIT 1', (instance_id, external_id)).fetchone()
        full = json.loads(row[0])
        reviewed = [r for r in full['locations'] if r['collection_allowed']]
        if not reviewed:
            raise SourceContextError('Nenhuma fonte com escopo revisado esta disponivel para esta empresa.')
        if len(reviewed) > 100:
            raise SourceContextError('O resumo excedeu o limite de fontes revisadas por empresa.')
        inventory = self.inventory(instance_id, profile['database'])
        indexed = {(r['schema'], r['name']): r for r in inventory['relations']}
        from dataclasses import replace
        results = []
        with connect_read_only(replace(config, database=profile['database']), password) as connection:
            for location in reviewed:
                current = next(c for c in self.companies(instance_id) if c['external_id'] == external_id)
                if not current['eligible']:
                    raise SourceContextError('A elegibilidade venceu durante a coleta; confirme novamente no provedor.')
                relation = indexed[(location['schema'], location['relation'])]
                dates = [c['name'] for c in relation['columns'] if c['data_type'] in {'date', 'timestamp without time zone', 'timestamp with time zone'}]
                projections = ['COUNT(*)']
                for column in dates:
                    projections += [f'MIN({quote_identifier(column)})', f'MAX({quote_identifier(column)})']
                params = ()
                where = ''
                if location['scope'] == 'reviewed_family_link':
                    link = location['link']
                    source_schema, source_name = link['source_relation'].split('.')
                    params = (link['source_filter']['equals'],)
                    where = ' WHERE ' + quote_identifier(link['target_key']) + ' IN (SELECT DISTINCT ' + quote_identifier(link['source_key']) + ' FROM ' + quote_identifier(source_schema) + '.' + quote_identifier(source_name) + ' WHERE ' + quote_identifier(link['source_filter']['column']) + '=%s)'
                elif location['scope'] in {'reviewed_company_column', 'reviewed_link'}:
                    link = location.get('link') if location['scope'] == 'reviewed_link' else None
                    key = link['source_company_column'] if link else location['company_columns'][0]
                    source_schema, source_name = link['source_relation'].split('.') if link else (location['schema'], location['relation'])
                    source_relation = indexed[(source_schema, source_name)]
                    dtype = next(c['data_type'] for c in source_relation['columns'] if c['name'] == key)
                    values = [external_id]
                    if external_id.isascii() and external_id.isdigit():
                        if dtype in {'smallint', 'integer', 'bigint'}:
                            values = [int(external_id)]
                        else:
                            values = list(dict.fromkeys([external_id, str(int(external_id)), external_id.zfill(profile['suffix_width'])]))
                    where = ' WHERE ' + quote_identifier(key) + ' IN (' + ','.join('%s' for _ in values) + ')'
                    if link:
                        where = ' WHERE ' + quote_identifier(link['target_key']) + ' IN (SELECT DISTINCT ' + quote_identifier(link['source_key']) + ' FROM ' + quote_identifier(source_schema) + '.' + quote_identifier(source_name) + where + ')'
                    params = tuple(values)
                query = 'SELECT ' + ', '.join(projections) + ' FROM ' + quote_identifier(location['schema']) + '.' + quote_identifier(location['relation']) + where
                try:
                    with connection.transaction():
                        values = connection.execute(query, params).fetchone()
                    periods = {}
                    for n, column in enumerate(dates):
                        minimum, maximum = values[1 + 2*n:3 + 2*n]
                        periods[column] = {'min': minimum.isoformat() if minimum is not None else None, 'max': maximum.isoformat() if maximum is not None else None}
                    breakdowns = self.classify_source(instance_id, external_id, connection, location, relation, where, params, values[0])
                    complete = all(b['status'] in {'COMPLETE', 'EMPTY'} for b in breakdowns)
                    link_coverage = None
                    if location['scope'] in {'reviewed_link', 'reviewed_family_link'}:
                        link = location['link']
                        source_schema, source_name = link['source_relation'].split('.')
                        source_key = 's.' + quote_identifier(link['source_key'])
                        target_key = 't.' + quote_identifier(link['target_key'])
                        source_scope = ('s.' + quote_identifier(link['source_filter']['column']) + '=%s' if location['scope'] == 'reviewed_family_link'
                                        else 's.' + quote_identifier(link['source_company_column']) + ' IN (' + ','.join('%s' for _ in params) + ')')
                        coverage_query = ('SELECT COUNT(*), SUM(CASE WHEN ' + source_key + ' IS NULL THEN 1 ELSE 0 END), '
                                          'SUM(CASE WHEN ' + source_key + ' IS NOT NULL AND NOT EXISTS (SELECT 1 FROM '
                                          + quote_identifier(location['schema']) + '.' + quote_identifier(location['relation']) + ' t WHERE '
                                          + target_key + '=' + source_key + ') THEN 1 ELSE 0 END) FROM '
                                          + quote_identifier(source_schema) + '.' + quote_identifier(source_name) + ' s WHERE ' + source_scope)
                        if not next(c for c in self.companies(instance_id) if c['external_id'] == external_id)['eligible']:
                            raise SourceContextError('A elegibilidade venceu durante a verificacao dos vinculos.')
                        with connection.transaction():
                            source_count, nulls, missing = connection.execute(coverage_query, params).fetchone()
                        link_coverage = {'source_records': source_count, 'null_reference_records': nulls or 0,
                                         'missing_reference_records': missing or 0,
                                         'status': 'MISSING_REFERENCES' if nulls or missing else 'COMPLETE'}
                        complete = complete and link_coverage['status'] == 'COMPLETE'
                    results.append({'schema': location['schema'], 'relation': location['relation'], 'entity': location['entity'], 'records': values[0], 'periods': periods,
                                    'classifications': breakdowns, 'classification_status': 'NOT_CONFIGURED' if not breakdowns else 'COMPLETE' if all(b['status'] in {'COMPLETE', 'EMPTY'} for b in breakdowns) else 'PARTIAL',
                                    **({'link_coverage': link_coverage} if link_coverage else {}), 'status': 'PASS' if complete else 'PARTIAL'})
                except Exception:
                    results.append({'schema': location['schema'], 'relation': location['relation'], 'entity': location['entity'], 'status': 'SOURCE_ERROR'})
        result = {'status': 'PARTIAL' if any(r['status'] != 'PASS' for r in results) else 'PASS',
                  'external_id': external_id, 'checked_at': datetime.now(timezone.utc).isoformat(),
                  'schema_fingerprint': context['schema_fingerprint'], 'sources': results,
                  'profile_sha256': context['profile_sha256'],
                  'business_row_values_returned': False, 'aggregates_only': True,
                  'notice': 'Contagens e intervalos nao constituem balancete nem conciliacao contabil.'}
        self.db.execute('INSERT INTO source_company_summaries VALUES(?,?,?,?,?)', (str(uuid4()), instance_id, external_id, result['checked_at'], json.dumps(result, ensure_ascii=False)))
        return result

    def classify_source(self, instance_id, external_id, connection, location, relation, where, params, expected_records):
        """Apply reviewed exact code labels; unknown codes never become a default class."""
        results = []
        available_columns = {c['name']: c for c in relation['columns']}
        for name, definition in location.get('dimensions', {}).items():
            if not next(c for c in self.companies(instance_id) if c['external_id'] == external_id)['eligible']:
                raise SourceContextError('A elegibilidade venceu durante a classificacao.')
            base = {'dimension': name, 'label': definition['label'], 'column': definition['column'],
                    'mode': definition.get('mode', 'code'), 'evidence_sha256': definition['evidence_sha256'], 'notes': definition['notes']}
            if definition['column'] not in available_columns:
                results.append({**base, 'status': 'MISSING_COLUMN', 'groups': []})
                continue
            numeric_types = {'smallint', 'integer', 'bigint', 'numeric', 'decimal', 'real', 'double precision'}
            supported_types = numeric_types if base['mode'] == 'sign' else {'smallint', 'integer', 'bigint', 'character varying', 'character', 'text', 'boolean'}
            if available_columns[definition['column']]['data_type'] not in supported_types:
                results.append({**base, 'status': 'UNSUPPORTED_TYPE', 'groups': []})
                continue
            column = quote_identifier(definition['column'])
            expression = column
            if base['mode'] == 'sign':
                expression = f"CASE WHEN {column}::text IN ('NaN','Infinity','-Infinity') THEN 'non_finite' WHEN {column}<0 THEN 'negative' WHEN {column}>0 THEN 'positive' WHEN {column}=0 THEN 'zero' ELSE NULL END"
            query = 'SELECT ' + expression + ', COUNT(*) FROM ' + quote_identifier(location['schema']) + '.' + quote_identifier(location['relation']) + where + ' GROUP BY 1 ORDER BY 1 LIMIT 33'
            try:
                with connection.transaction():
                    rows = connection.execute(query, params).fetchall()
                if len(rows) > 32:
                    results.append({**base, 'status': 'LIMIT_EXCEEDED', 'groups': []})
                    continue
                groups = []
                for value, count in rows:
                    key = str(value) if value is not None else None
                    too_long = key is not None and len(key) > 40
                    if too_long:
                        key = '[VALUE_TOO_LONG]'
                    label = None if too_long else definition['labels'].get(key)
                    groups.append({'source_code': key, 'label': label or 'Sem classificacao confirmada', 'records': count, 'mapped': label is not None})
                status = 'SOURCE_CHANGED' if sum(g['records'] for g in groups) != expected_records else 'EMPTY' if not groups else 'COMPLETE' if all(g['mapped'] for g in groups) else 'UNMAPPED_CODES'
                results.append({**base, 'status': status, 'groups': groups})
            except Exception:
                results.append({**base, 'status': 'SOURCE_ERROR', 'groups': []})
        return results
