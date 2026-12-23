"""Estado local do Studio e operações determinísticas da fundação portátil."""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from pari_models.accounting import Company, FiscalIdentity, Money, Provenance
from pari_sdk.contracts import ConnectorContext, SyncPage
from pari_sdk.contracts import CredentialRef, ConnectorError
from pari_sdk.adapters.nibo import NIBO_CAPABILITY, NiboFinancialConnector
from pari_sdk.manifest import ConnectorManifest, ConnectorRegistry
from pari_sdk.validation import validate_sync_page
from .validation import validate_bank_balance
from .discovery import AlterdataDiscoveryService, DiscoveryContextStore
from pari_sdk.discovery.postgres import DiscoveryError
from .postgres import PostgresConnectionConfig, PostgresConnectionError
from .source_context import SourceContextService, SourceContextError
from .repositories import RepositoryService
from .output_repositories import OutputRepositoryService
from .repository_index import RepositoryIndex
from .packages import PackageError
from .fiscal import FiscalService
from .reconciliation_service import ReconciliationService
from .workflow import WorkflowService
from .ai_bridge import AiBridge
from .assistant import AssistantService


class AppError(ValueError):
    """Somente mensagens públicas e acionáveis atravessam a fronteira do Studio."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def exact_keys(payload: object, required: set[str], optional: set[str] = frozenset()) -> dict:
    if not isinstance(payload, dict) or not required <= payload.keys() or set(payload) - required - optional:
        raise AppError("Os campos enviados não correspondem à operação solicitada.")
    return payload


def clean_text(value: object, *, maximum: int = 80) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum or any(ord(c) < 32 for c in value):
        raise AppError("Preencha o nome com um texto válido.")
    return value.strip()


def synthetic_manifest(kind: str) -> dict:
    if kind not in {"demo.accounting", "demo.documents"}:
        raise AppError("Este conector não está disponível para instalação.")
    accounting = kind == "demo.accounting"
    return {
        "schema_version": "1.0.0", "id": kind,
        "name": "Contabilidade demonstrativa" if accounting else "Documentos demonstrativos",
        "version": "1.0.0", "author": "Projeto Pari", "license": "Apache-2.0", "sdk_major": 1,
        "category": "accounting" if accounting else "document-repository",
        "entry_point": "pari_core.local_app:SyntheticConnector",
        "capabilities": ["companies.read", "accounting.read"] if accounting else ["documents.browse"],
        "configuration_schema": {"type": "object", "additionalProperties": False,
                                 "properties": {"sample_size": {"type": "integer", "minimum": 1, "maximum": 3}}},
        "authentication": [], "required_permissions": ["synthetic.read"], "dependencies": [],
        # Integridade do descritor interno, não de pacote externo de código executável.
        "integrity": {"algorithm": "sha256", "digest": hashlib.sha256(kind.encode()).hexdigest()},
        "distribution": "public",
    }


def nibo_manifest() -> dict:
    return {
        "schema_version": "1.0.0", "id": "nibo.finance", "name": "Nibo Financeiro",
        "version": "0.1.0", "author": "Projeto Pari", "license": "Apache-2.0", "sdk_major": 1,
        "category": "financial", "entry_point": "pari_sdk.adapters.nibo:NiboFinancialConnector",
        "capabilities": [NIBO_CAPABILITY],
        "configuration_schema": {"type": "object", "additionalProperties": False,
                                 "properties": {"company_id": {"type": "string", "minLength": 1, "maxLength": 128}}},
        "authentication": ["api-token:ApiToken"], "required_permissions": ["financial.read"], "dependencies": [],
        "integrity": {"algorithm": "sha256", "digest": hashlib.sha256(b"pari:nibo.finance:v1").hexdigest()},
        "distribution": "public",
    }


def nibo_mcp_manifest() -> dict:
    descriptor = nibo_manifest()
    descriptor.update(id="nibo.contador.mcp", name="Nibo Contador (MCP)", category="document-repository",
                      entry_point="pari_core.local_app:NiboMcpHost",
                      capabilities=["nibo.mcp.tools", "nibo.clients.read"],
                      configuration_schema={"type": "object", "additionalProperties": False, "properties": {}},
                      authentication=["oauth2:pkce"], required_permissions=["nibo.mcp.read"])
    descriptor["integrity"]["digest"] = hashlib.sha256(b"pari:nibo.contador.mcp:v1").hexdigest()
    return descriptor


def builtin_manifest(kind: str) -> dict:
    if kind == "nibo.contador.mcp":
        return nibo_mcp_manifest()
    if kind == "nibo.finance":
        return nibo_manifest()
    if kind == "alterdata.postgres":
        return alterdata_manifest()
    return synthetic_manifest(kind)


def alterdata_manifest() -> dict:
    return {
        "schema_version": "1.0.0", "id": "alterdata.postgres", "name": "Alterdata PostgreSQL",
        "version": "0.1.0", "author": "Projeto Pari", "license": "Apache-2.0", "sdk_major": 1,
        "category": "accounting", "entry_point": "pari_core.discovery:AlterdataDiscoveryService",
        "capabilities": ["catalog.discover", "company.coverage.discover"],
        "configuration_schema": {"type": "object", "additionalProperties": False,
                                 "properties": {"host": {"type": "string"}, "database": {"type": "string"},
                                                "username": {"type": "string"}, "port": {"type": "integer"},
                                                "sslmode": {"type": "string"}, "sslrootcert": {"type": "string"}}},
        "authentication": ["password:os-vault"], "required_permissions": ["accounting.catalog.read"], "dependencies": [],
        "integrity": {"algorithm": "sha256", "digest": hashlib.sha256(b"pari:alterdata.postgres:v1").hexdigest()},
        "distribution": "public",
    }


class LocalApplication:
    def __init__(self, directory: Path, *, host_transport=None):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.directory / "pari.sqlite3", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.host_transport = host_transport
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA trusted_schema = OFF")
        self.db.execute("PRAGMA journal_mode = WAL")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in {0, 1}:
            raise AppError("Esta base foi criada por uma versão mais recente do Pari.")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS preferences (
            id INTEGER PRIMARY KEY CHECK(id=1), workspace_name TEXT NOT NULL,
            default_year INTEGER NOT NULL, onboarding_complete INTEGER NOT NULL,
            demo_loaded INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 1
          );
          CREATE TABLE IF NOT EXISTS connector_instances (
            id TEXT PRIMARY KEY, connector_id TEXT NOT NULL, label TEXT NOT NULL,
            manifest TEXT NOT NULL, enabled INTEGER NOT NULL,
            sample_size INTEGER NOT NULL DEFAULT 3, state TEXT NOT NULL,
            last_tested TEXT, last_result TEXT, created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS audit_events (
            id TEXT PRIMARY KEY, operation TEXT NOT NULL, resource_id TEXT NOT NULL,
            outcome TEXT NOT NULL, created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS connector_configurations (
            instance_id TEXT PRIMARY KEY REFERENCES connector_instances(id) ON DELETE CASCADE,
            configuration_json TEXT NOT NULL
          );
          PRAGMA user_version=1;
        """)
        self.discovery_store = DiscoveryContextStore(self.db)
        self.source_context = SourceContextService(self.db)
        self.repositories = RepositoryService(self.db,self.directory.parent,eligible=self._repository_company_eligible,audit=self.audit,transport=host_transport)
        self.outputs = OutputRepositoryService(self.repositories)
        self.repository_index = RepositoryIndex(self.repositories)
        self.fiscal = FiscalService(self.db,self.directory.parent,company=self.fiscal_company,audit=self.audit,transport=host_transport)
        self.engine = ReconciliationService(self.db,self.directory.parent,company=self.fiscal_company,audit=self.audit)
        self.workflow = WorkflowService(self)
        self.ai_bridge = AiBridge(self)
        self.assistant = AssistantService(self)
        self.db.execute("INSERT OR IGNORE INTO preferences VALUES(1, ?, ?, 0, 0, 1)", ("Meu espaço de trabalho", date.today().year))

    def close(self):
        self.db.close()

    def fiscal_company(self, instance_id, company_code):
        if not self._repository_company_eligible(instance_id,company_code):
            raise ConnectorError(code='CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        company = next(c for c in self.source_context.companies(instance_id) if c['external_id']==company_code)
        if not re.fullmatch(r'\d{14}',company['tax_id']):
            raise ConnectorError(code='FISCAL_CNPJ_REQUIRED')
        return {'source_instance_id':instance_id,'company_code':company_code,'tax_id':company['tax_id'],'name':company['name']}

    def _repository_company_eligible(self, instance_id, company_code):
        instance=next((i for i in self.instances() if i['id']==instance_id),None)
        if not instance or not instance['enabled'] or instance['connector_id']!='alterdata.postgres':
            return False
        try:
            return any(c['external_id']==company_code and c['eligible'] for c in self.source_context.companies(instance_id))
        except SourceContextError:
            return False

    def repository_operation(self,operation,payload):
        methods={'repository.list':self.repositories.list_repositories,'repository.create':self.repositories.create,
                 'repository.cloud.register':self.repositories.register_cloud,
                 'repository.browse':self.repositories.browse,'repository.document.queue':self.repositories.enqueue,
                 'repository.queue.list':self.repositories.jobs,'repository.documents':self.repositories.documents,'repository.preparation':self.repositories.preparation,
                 'repository.job.run':self.repositories.run,'repository.job.retry':self.repositories.retry}
        methods.update({'repository.output.import':self.outputs.import_package,'repository.output.packages':self.outputs.packages,
                        'repository.output.review':self.outputs.review,'repository.output.queue':self.outputs.enqueue,
                        'repository.output.jobs':self.outputs.jobs,'repository.output.run':self.outputs.run,'repository.output.retry':self.outputs.retry})
        methods.update({'repository.mapping.list':self.repository_index.mappings,'repository.mapping.save':self.repository_index.map_folder,
                        'repository.index.queue':self.repository_index.enqueue,'repository.index.jobs':self.repository_index.jobs,
                        'repository.index.resources':self.repository_index.resources,'repository.index.run':self.repository_index.run,
                        'repository.index.resume':self.repository_index.resume})
        try:
            if operation=='repository.queue.list':return self.repositories.jobs(payload)
            if operation in {'repository.list','repository.documents','repository.output.packages','repository.output.jobs'}:
                exact_keys(payload,set())
                return methods[operation]()
            return methods[operation](payload)
        except ConnectorError as error:
            messages={'CURRENT_COMPANY_ELIGIBILITY_REQUIRED':'Confirme a atividade da empresa em Integrações antes de preparar documentos.',
                      'REPOSITORY_UNAVAILABLE':'A pasta não está disponível. Confira o acesso à rede ou selecione outra pasta.',
                      'REPOSITORY_PRIVATE_STORAGE_BLOCKED':'Escolha uma pasta de documentos separada do armazenamento interno e do Cofre do Pari.',
                      'REPOSITORY_LISTING_CHANGED':'A pasta mudou durante a navegação. Atualize a lista para continuar.',
                      'REPOSITORY_ROOT_CHANGED':'O local da pasta mudou. Selecione a pasta novamente.',
                      'OUTPUT_PACKAGE_COMPANY_MISMATCH':'A empresa do manifesto não corresponde à empresa selecionada. Confira o pacote antes de importar.',
                      'MICROSOFT_SIGN_IN_REQUIRED':'Entre novamente na conta Microsoft para consultar esta pasta.',
                      'CLOUD_PERMISSION_REQUIRED':'A Microsoft não autorizou esta pasta. Confira o consentimento e a concessão ao site.',
                      'REPOSITORY_JOB_CANNOT_RETRY':'Esta tarefa não pode ser retomada. Confira o estado e a versão do arquivo.'}
            raise AppError(messages.get(error.code,'Não foi possível concluir a operação de documentos. Confira a pasta, a empresa e o estado da tarefa.')) from None
        except (PackageError,ValueError,KeyError,TypeError,OSError):
            raise AppError('Não foi possível validar o pacote. Confira manifesto, arquivos, empresa e permissões de acesso.') from None

    def audit(self, operation: str, resource_id: str, outcome: str = "success"):
        self.db.execute("INSERT INTO audit_events VALUES(?,?,?,?,?)", (str(uuid4()), operation, resource_id, outcome, now()))

    def preferences(self) -> dict:
        row = dict(self.db.execute("SELECT workspace_name, default_year, onboarding_complete, demo_loaded, revision FROM preferences WHERE id=1").fetchone())
        row["onboarding_complete"] = bool(row["onboarding_complete"])
        row["demo_loaded"] = bool(row["demo_loaded"])
        return row

    def _save_preferences(self, payload: dict, *, setup: bool) -> dict:
        required = {"workspace_name", "default_year", "mode"} if setup else {"workspace_name", "default_year", "expected_revision"}
        exact_keys(payload, required)
        name = clean_text(payload["workspace_name"])
        year = payload["default_year"]
        if type(year) is not int or not 2000 <= year <= date.today().year + 1:
            raise AppError("Escolha um exercício entre 2000 e o próximo ano.")
        current = self.preferences()
        if setup:
            if current["onboarding_complete"]:
                raise AppError("A configuração inicial já foi concluída. Use as configurações.")
            if payload["mode"] not in {"empty", "demo"}:
                raise AppError("Escolha como deseja começar.")
            demo = int(payload["mode"] == "demo")
            self.db.execute("UPDATE preferences SET workspace_name=?, default_year=?, onboarding_complete=1, demo_loaded=?, revision=revision+1 WHERE id=1", (name, year, demo))
        else:
            if type(payload["expected_revision"]) is not int:
                raise AppError("Atualize a tela antes de salvar.")
            changed = self.db.execute("UPDATE preferences SET workspace_name=?, default_year=?, revision=revision+1 WHERE id=1 AND revision=?", (name, year, payload["expected_revision"])).rowcount
            if not changed:
                raise AppError("As preferências mudaram em outra tela. Atualize antes de salvar.")
        self.audit("setup.completed" if setup else "preferences.updated", "workspace")
        return self.bootstrap()

    def instances(self) -> list[dict]:
        result = []
        for row in self.db.execute("SELECT * FROM connector_instances ORDER BY created_at, id"):
            item = dict(row)
            item["manifest"] = json.loads(item["manifest"])
            item["enabled"] = bool(item["enabled"])
            configuration = self.db.execute("SELECT configuration_json FROM connector_configurations WHERE instance_id=?", (item["id"],)).fetchone()
            item["configuration"] = json.loads(configuration[0]) if configuration else {}
            result.append(item)
        return result

    def bootstrap(self) -> dict:
        preferences = self.preferences()
        return {"preferences": preferences, "catalog": [synthetic_manifest(k) for k in ("demo.accounting", "demo.documents")] + [nibo_mcp_manifest(), alterdata_manifest()],
                "instances": self.instances(), "dashboard": self.dashboard(preferences["demo_loaded"], preferences["default_year"]),
                "storage": {"mode": "local", "schema_version": 1},
                "audit_count": self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]}

    @staticmethod
    def dashboard(loaded: bool, year: int) -> dict:
        if not loaded:
            return {"synthetic": False, "companies": [], "transactions": [], "reconciliations": [], "opening_minor": None, "closing_minor": None}
        return {"synthetic": True,
                "companies": [{"id": "demo-horizonte", "name": "Horizonte Serviços", "initials": "HS"},
                              {"id": "demo-aurora", "name": "Aurora Comércio", "initials": "AC"},
                              {"id": "demo-vertice", "name": "Vértice Consultoria", "initials": "VC"}],
                "opening_minor": 300000, "closing_minor": 720000,
                "transactions": [
                    {"id": "demo-t1", "date": f"{year}-01-05", "description": "Recebimento de serviços", "amount_minor": 450000, "kind": "Entrada"},
                    {"id": "demo-t2", "date": f"{year}-01-08", "description": "Pagamento a fornecedor", "amount_minor": -185000, "kind": "Saída"},
                    {"id": "demo-t3", "date": f"{year}-01-12", "description": "Recebimento de contrato", "amount_minor": 320000, "kind": "Entrada"},
                    {"id": "demo-t4", "date": f"{year}-01-16", "description": "Despesa de ocupação", "amount_minor": -120000, "kind": "Saída"},
                    {"id": "demo-t5", "date": f"{year}-01-20", "description": "Pagamento de serviços", "amount_minor": -45000, "kind": "Saída"}],
                "reconciliations": [
                    {"id": "demo-r1", "company": "Horizonte Serviços", "initials": "HS", "period": f"01/{year}", "records": 5, "state": "ready", "label": "Pronta para conferir"},
                    {"id": "demo-r2", "company": "Aurora Comércio", "initials": "AC", "period": f"01/{year}", "records": 0, "state": "empty", "label": "Exemplo sem documentos"},
                    {"id": "demo-r3", "company": "Vértice Consultoria", "initials": "VC", "period": f"01/{year}", "records": 0, "state": "empty", "label": "Exemplo sem documentos"}]}

    def install_connector(self, payload: dict) -> dict:
        optional = {"company_id", "host", "port", "database", "username", "sslmode", "sslrootcert"}
        exact_keys(payload, {"connector_id", "label", "sample_size"}, optional)
        descriptor = builtin_manifest(payload["connector_id"])
        parsed = ConnectorManifest.parse(descriptor)
        label = clean_text(payload["label"])
        size = payload["sample_size"]
        if type(size) is not int or not 1 <= size <= 3:
            raise AppError("Escolha entre uma e três empresas demonstrativas.")
        identifier = str(uuid4())
        configuration = {}
        if parsed.id == "nibo.finance":
            company_id = payload.get("company_id")
            if not isinstance(company_id, str) or not 1 <= len(company_id.strip()) <= 128 or any(ord(char) < 32 for char in company_id):
                raise AppError("Informe o identificador da empresa no Nibo.")
            configuration = {"company_id": company_id.strip()}
        elif parsed.id == "alterdata.postgres":
            keys = {"host", "port", "database", "username", "sslmode", "sslrootcert"}
            if not keys <= payload.keys():
                raise AppError("Complete os dados do servidor PostgreSQL e a validação TLS.")
            configuration = {key: payload[key] for key in keys}
            configuration["sslrootcert"] = configuration["sslrootcert"] or None
            try:
                PostgresConnectionConfig(**configuration)
            except (TypeError, ValueError):
                raise AppError("A configuração PostgreSQL ou TLS é inválida.") from None
        elif set(payload) - {"connector_id", "label", "sample_size"}:
            raise AppError("Este conector nÃ£o aceita configurações adicionais.")
        registry = ConnectorRegistry()
        registry.register(parsed, ConnectorContext(organization_id="demo-workspace", company_ids=frozenset({"demo-horizonte"}), instance_id=identifier,
                                                   granted_permissions=parsed.required_permissions))
        self.db.execute("INSERT INTO connector_instances VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (identifier, parsed.id, label, json.dumps(descriptor), 1, size, "not_tested", None, None, now()))
        self.db.execute("INSERT INTO connector_configurations VALUES(?,?)", (identifier, json.dumps(configuration)))
        self.audit("connector.installed", identifier)
        return self.bootstrap()

    def instance(self, identifier: object) -> dict:
        if not isinstance(identifier, str):
            raise AppError("Selecione uma instância válida.")
        rows = [item for item in self.instances() if item["id"] == identifier]
        if not rows:
            raise AppError("A instância não foi localizada. Atualize a lista.")
        return rows[0]

    def mutate_connector(self, operation: str, payload: dict) -> dict:
        item = self.instance(payload.get("id") if isinstance(payload, dict) else None)
        expected = {"id", "enabled"} if operation == "connector.toggle" else {"id"} if operation == "connector.remove" else {"id", "label", "sample_size"}
        if operation == "connector.configure" and item["connector_id"] == "nibo.finance":
            expected.add("company_id")
        if operation == "connector.configure" and item["connector_id"] == "alterdata.postgres":
            expected |= {"host", "port", "database", "username", "sslmode", "sslrootcert"}
        exact_keys(payload, expected)
        if operation == "connector.toggle":
            if type(payload["enabled"]) is not bool:
                raise AppError("O estado da conexão deve ser explícito.")
            self.db.execute("UPDATE connector_instances SET enabled=? WHERE id=?", (int(payload["enabled"]), item["id"]))
        elif operation == "connector.configure":
            label = clean_text(payload["label"])
            size = payload["sample_size"]
            if type(size) is not int or not 1 <= size <= 3:
                raise AppError("Escolha entre uma e três empresas demonstrativas.")
            if item["connector_id"] == "nibo.finance":
                company_id = payload["company_id"]
                if not isinstance(company_id, str) or not 1 <= len(company_id.strip()) <= 128 or any(ord(char) < 32 for char in company_id):
                    raise AppError("Invalid Nibo company identifier.")
                configuration = {"company_id": company_id.strip()}
                self.db.execute("INSERT INTO connector_configurations VALUES(?,?) ON CONFLICT(instance_id) DO UPDATE SET configuration_json=excluded.configuration_json", (item["id"], json.dumps(configuration)))
            elif item["connector_id"] == "alterdata.postgres":
                configuration = {key: payload[key] for key in ("host", "port", "database", "username", "sslmode", "sslrootcert")}
                configuration["sslrootcert"] = configuration["sslrootcert"] or None
                try:
                    PostgresConnectionConfig(**configuration)
                except (TypeError, ValueError):
                    raise AppError("A configuração PostgreSQL ou TLS é inválida.") from None
                self.db.execute("INSERT INTO connector_configurations VALUES(?,?) ON CONFLICT(instance_id) DO UPDATE SET configuration_json=excluded.configuration_json", (item["id"], json.dumps(configuration)))
            self.db.execute("UPDATE connector_instances SET label=?, sample_size=?, state='not_tested', last_tested=NULL, last_result=NULL WHERE id=?", (label, size, item["id"]))
        elif operation == "connector.remove":
            self.db.execute("DELETE FROM connector_configurations WHERE instance_id=?", (item["id"],))
            self.db.execute("DELETE FROM connector_instances WHERE id=?", (item["id"],))
        else:
            raise AppError("Operação de conector indisponível.")
        self.audit(operation, item["id"])
        return self.bootstrap()

    def test_connector(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
            raise AppError("Select a valid connector.")
        item = self.instance(payload["id"])
        if not item["enabled"]:
            raise AppError("Habilite a instância antes de testar a conexão.")
        # Apenas implementações internas determinadas em código; nenhum entry point é importado.
        if item["connector_id"] == "nibo.finance":
            exact_keys(payload, {"id", "credential_id"})
            return self.test_nibo_connector(item, payload["credential_id"])
        exact_keys(payload, {"id"})
        synthetic_manifest(item["connector_id"])
        entity = Company(id="demo-horizonte", organization_id="demo-workspace", company_id="demo-horizonte", name="Horizonte Serviços (demonstração)",
                         fiscal_identity=FiscalIdentity(country="ZZ", scheme="synthetic", value="demo-001", verified=True),
                         provenance=(Provenance(connector_id=item["connector_id"], instance_id=item["id"], external_id="demo-external-001",
                                                source_document_id="demo-source", locator="registro sintético 1", sha256="a" * 64,
                                                observed_at=datetime.now(timezone.utc)),))
        validate_sync_page(SyncPage(records=(entity,), next_cursor=None), ConnectorContext(
            organization_id="demo-workspace", company_ids=frozenset({"demo-horizonte"}), instance_id=item["id"], granted_permissions=frozenset({"synthetic.read"})))
        self.db.execute("UPDATE connector_instances SET state='healthy', last_tested=?, last_result=? WHERE id=?", (now(), "Contrato sintético e permissões conferidos. Nenhuma API externa consultada.", item["id"]))
        self.audit("connector.tested", item["id"])
        return self.bootstrap()

    def test_nibo_connector(self, item: dict, credential_id: object) -> dict:
        if self.host_transport is None:
            raise AppError("Secure host transport is unavailable.")
        if not isinstance(credential_id, str):
            raise AppError("Select a credential linked to this connector.")
        company_id = item["configuration"].get("company_id")
        if not isinstance(company_id, str) or not company_id:
            raise AppError("Configure the Nibo company identifier before testing.")
        try:
            context = ConnectorContext(
                organization_id="pari-local", company_ids=frozenset({company_id}),
                instance_id=item["id"], granted_permissions=frozenset({"financial.read"}),
                credential_refs=(CredentialRef(id=credential_id),),
            )
            status = NiboFinancialConnector(self.host_transport).test_connection(context)
        except (ConnectorError, ValueError) as error:
            code = error.code if isinstance(error, ConnectorError) else "INVALID_NIBO_CONFIGURATION"
            self.db.execute("UPDATE connector_instances SET state='error', last_tested=?, last_result=? WHERE id=?", (now(), code, item["id"]))
            self.audit("connector.tested", item["id"], "fail")
            raise AppError(f"Nibo test failed: {code}.") from None
        self.db.execute("UPDATE connector_instances SET state='healthy', last_tested=?, last_result=? WHERE id=?", (now(), status.code, item["id"]))
        self.audit("connector.tested", item["id"], "pass")
        return self.bootstrap()

    def discover_alterdata(self, payload: dict) -> dict:
        exact_keys(payload, {"id", "password"})
        item = self.instance(payload["id"])
        if item["connector_id"] != "alterdata.postgres" or not item["enabled"]:
            raise AppError("Enable a configured Alterdata instance first.")
        password = payload["password"]
        if not isinstance(password, str) or not password:
            raise AppError("An active database credential is required.")
        try:
            config = PostgresConnectionConfig(**item["configuration"])
            service = AlterdataDiscoveryService(self.discovery_store)
            discovery = service.discover_postgres(item["id"], config, password, companies=())
        except DiscoveryError:
            self.db.execute("UPDATE connector_instances SET state='error', last_tested=?, last_result=? WHERE id=?", (now(), "CATALOG_LIMIT_EXCEEDED", item["id"]))
            self.audit("alterdata.catalog.discovered", item["id"], "fail")
            raise AppError("Conexao autenticada, mas o catalogo excedeu os limites da descoberta. Atualize o Pari ou selecione um banco em Detalhes tecnicos.") from None
        except PostgresConnectionError as error:
            self.db.execute("UPDATE connector_instances SET state='error', last_tested=?, last_result=? WHERE id=?", (now(), error.code, item["id"]))
            self.audit("alterdata.catalog.discovered", item["id"], "fail")
            raise AppError(str(error)) from None
        except (TypeError, ValueError, RuntimeError):
            self.db.execute("UPDATE connector_instances SET state='error', last_tested=?, last_result=? WHERE id=?", (now(), "ALTERDATA_DISCOVERY_FAILED", item["id"]))
            self.audit("alterdata.catalog.discovered", item["id"], "fail")
            raise AppError("Nao foi possivel conectar ao servidor. Confira IP, usuario, senha e se o PostgreSQL aceita conexoes da rede. Em opcoes avancadas, informe o banco caso a localizacao automatica falhe.") from None
        runs = discovery["runs"]
        failed = discovery["failed_databases"]
        relation_count = sum(run["relation_count"] for run in runs)
        directory = None
        has_profile = self.db.execute("SELECT 1 FROM source_mapping_profiles WHERE instance_id=?", (item["id"],)).fetchone()
        if has_profile:
            try:
                directory = self.source_context.sync_directory(item["id"], config, password)
            except (ValueError, RuntimeError):
                directory = {"status": "FAILED", "message": "Catalogo salvo; revise o perfil para atualizar empresas."}
        result = {"status": "PARTIAL" if failed else "PASS", "directory": directory, "failed_databases": failed, "runs": list(runs), "database_count": len(runs),
                  "relation_count": relation_count,
                  "company_mapping": "PENDING_ELIGIBILITY_PROVIDER", "content_read": False}
        self.db.execute("UPDATE connector_instances SET state='healthy', last_tested=?, last_result=? WHERE id=?", (now(), f"{len(runs)} banco(s) mapeados; {len(failed)} sem acesso. {relation_count} estruturas localizadas. Nenhum lancamento foi lido.", item["id"]))
        self.audit("alterdata.catalog.discovered", item["id"], "pass")
        return result

    def source_operation(self, operation: str, payload: dict) -> dict:
        if operation == 'source.eligibility.apply':
            exact_keys(payload, {'id', 'provider_id', 'records', 'checked_at', 'valid_until', 'evidence_sha256'})
            item = self.instance(payload['id'])
            if item['connector_id'] != 'alterdata.postgres' or not item['enabled']:
                raise AppError('Selecione uma conexao Alterdata habilitada.')
            result = self.source_context.apply_provider_snapshot(item['id'], payload)
            self.audit('source.eligibility.synced', item['id'])
            return result
        required = {"id", "company_code", "password"} if operation == "source.summary" else {"id", "profile"} if operation == "source.profile.import" else {"id", "password"} if operation == "source.directory" else {"id", "company_code"} if operation == "source.context" else {"id"}
        exact_keys(payload, required, {"offset"} if operation == "source.context" else set())
        item = self.instance(payload["id"])
        if item["connector_id"] != "alterdata.postgres" or not item["enabled"]:
            raise AppError("Selecione uma conexao Alterdata habilitada.")
        try:
            if operation == 'source.eligibility.invalidate':
                self.db.execute('DELETE FROM source_eligibility WHERE instance_id=?', (item['id'],))
                self.audit('source.eligibility.invalidated', item['id'])
                return {'status': 'PASS'}
            if operation == 'source.profile.get':
                return self.source_context.profile(item['id'])
            if operation == "source.profile.import":
                self.source_context.import_profile(item["id"], payload["profile"])
                self.audit("source.profile.imported", item["id"])
                return {"status": "PASS"}
            if operation == "source.directory":
                result = self.source_context.sync_directory(item["id"], PostgresConnectionConfig(**item["configuration"]), payload["password"])
                self.audit("source.directory.synced", item["id"])
                return result
            if operation == "source.summary":
                result = self.source_context.summarize_company(item["id"], payload["company_code"], PostgresConnectionConfig(**item["configuration"]), payload["password"])
                self.audit("source.company.summary", item["id"])
                return result
            if operation == "source.context":
                return self.source_context.company_context(item["id"], payload["company_code"], offset=payload.get("offset", 0))
            return {"companies": self.source_context.companies(item["id"])}
        except SourceContextError as error:
            raise AppError(str(error)) from None
        except PostgresConnectionError as error:
            raise AppError(str(error)) from None
        except (ValueError, RuntimeError, TypeError):
            raise AppError("Nao foi possivel obter o contexto desta fonte. Confira o perfil revisado e as permissoes.") from None

    def inspect_manifest(self, payload: dict) -> dict:
        exact_keys(payload, {"manifest"})
        descriptor = payload["manifest"]
        if not isinstance(descriptor, dict):
            raise AppError("O arquivo não contém um manifesto válido.")
        parsed = ConnectorManifest.parse(descriptor)
        return {"id": parsed.id, "name": parsed.name, "version": parsed.version,
                "distribution": parsed.distribution, "capabilities": sorted(parsed.capabilities),
                "permissions": sorted(parsed.required_permissions), "executable": False,
                "message": "Manifesto compatível. A instalação de código externo aguarda o isolamento de conectores; nenhum código foi executado."}

    def export_profile(self, payload: dict) -> dict:
        exact_keys(payload, set())
        preferences = self.preferences()
        # Lista positiva explícita: nenhum caminho, senha, referência de cofre ou ID privado de instância.
        return {"schema_version": "1.0.0", "preferences": {"workspace_name": preferences["workspace_name"], "default_year": preferences["default_year"]},
                "connector_templates": [{"connector_id": item["connector_id"], "label": item["label"], "sample_size": item["sample_size"], "enabled": False}
                                        for item in self.instances() if item["manifest"]["distribution"] == "public"]}

    def import_profile(self, payload: dict) -> dict:
        exact_keys(payload, {"profile"})
        profile = exact_keys(payload["profile"], {"schema_version", "preferences", "connector_templates"})
        if profile["schema_version"] != "1.0.0" or not isinstance(profile["connector_templates"], list) or len(profile["connector_templates"]) > 20:
            raise AppError("Versão ou tamanho de perfil incompatível.")
        preferences = exact_keys(profile["preferences"], {"workspace_name", "default_year"})
        name = clean_text(preferences["workspace_name"])
        year = preferences["default_year"]
        if type(year) is not int or not 2000 <= year <= date.today().year + 1:
            raise AppError("O exercício do perfil é inválido.")
        templates = []
        for item in profile["connector_templates"]:
            exact_keys(item, {"connector_id", "label", "sample_size", "enabled"})
            builtin_manifest(item["connector_id"])
            clean_text(item["label"])
            if item["enabled"] is not False or type(item["sample_size"]) is not int or not 1 <= item["sample_size"] <= 3:
                raise AppError("Perfis importados devem conter conexões desabilitadas e configurações válidas.")
            templates.append(item)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("UPDATE preferences SET workspace_name=?, default_year=?, revision=revision+1 WHERE id=1", (name, year))
            for template in templates:
                identifier = str(uuid4())
                descriptor = builtin_manifest(template["connector_id"])
                self.db.execute("INSERT INTO connector_instances VALUES(?,?,?,?,?,?,?,?,?,?)", (identifier, template["connector_id"], template["label"], json.dumps(descriptor), 0, template["sample_size"], "not_tested", None, None, now()))
                self.db.execute("INSERT INTO connector_configurations VALUES(?,?)", (identifier, "{}"))
            self.audit("profile.imported", "workspace")
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return self.bootstrap()

    def dispatch(self, operation: str, payload: dict) -> dict:
        if operation.startswith('ai.'):
            methods = {'ai.prepare': self.ai_bridge.prepare, 'ai.session.create': self.assistant.create,
                'ai.snapshot': self.assistant.snapshot, 'ai.message': self.assistant.message,
                'ai.approve': self.assistant.approve, 'ai.cancel': self.assistant.cancel,
                'ai.interpret.context': self.assistant.interpretation_context,
                'ai.interpret.result': self.assistant.interpreted}
            if operation not in methods:
                raise AppError('Operação do assistente indisponível.')
            try:
                return methods[operation](payload)
            except (ValueError, ConnectorError, SourceContextError, TypeError, KeyError):
                raise AppError('Confira a empresa, a fonte habilitada e os exercícios da proposta.') from None
        if operation=='source.accounting.read':
            try:
                from .accounting_source import read_page
                return read_page(self,payload)
            except (ConnectorError,PostgresConnectionError) as failure:
                return {'state':'blocked','code':failure.code,'checkpoint':payload.get('checkpoint',{})}
            except Exception:return {'state':'blocked','code':'WORKFLOW_SOURCE_PROFILE_INVALID','checkpoint':payload.get('checkpoint',{})}
        if operation.startswith('workflow.'):
            if operation in {'workflow.folder.decide','workflow.folder.map'}:
                try:return (self.workflow.discovery.map_selected if operation=='workflow.folder.map' else self.workflow.discovery.decide)(payload)
                except (ValueError,ConnectorError,TypeError,KeyError):raise AppError('A busca mudou ou a escolha não está disponível. Atualize a etapa e confira as pastas antes de confirmar.') from None
            methods={'workflow.create':self.workflow.create,'workflow.snapshot':self.workflow.snapshot,'workflow.action':self.workflow.action,
                     'workflow.layout':self.workflow.layout,'workflow.tick':self.workflow.tick,'workflow.ready':self.workflow.ready,'workflow.authorize-host':self.workflow.authorize_host,'workflow.upgrade':self.workflow.upgrade}
            if operation not in methods:raise AppError('Operação de automação indisponível.')
            try:return methods[operation](payload)
            except (ValueError,ConnectorError,TypeError,KeyError):raise AppError('Confira a empresa, os exercícios e o estado da automação antes de continuar.') from None
        if operation.startswith('engine.'):
            methods={'engine.queue':self.engine.queue,'engine.run':self.engine.run,'engine.snapshot':self.engine.snapshot,
                     'engine.ingest':self.engine.ingest,'engine.report':self.engine.report,'engine.report.file':self.engine.report_file}
            if operation not in methods:raise AppError('Operação contábil indisponível.')
            try:return methods[operation](payload)
            except (ValueError,ConnectorError,TypeError,KeyError):
                raise AppError('Confira a empresa ativa, os anos e as evidências. O resultado anterior foi preservado.') from None
        if operation.startswith('fiscal.'):
            try:
                if operation=='fiscal.company':
                    exact_keys(payload,{'source_instance_id','company_code'})
                    return self.fiscal_company(payload['source_instance_id'],payload['company_code'])
                methods={'fiscal.queue':self.fiscal.enqueue,'fiscal.snapshot':self.fiscal.snapshot,'fiscal.run':self.fiscal.run,'fiscal.reprocess':self.fiscal.reprocess,'fiscal.document.file':self.fiscal.document_file,'fiscal.cursor.adopt':self.fiscal.adopt_server_cursor}
                if operation not in methods: raise AppError('Operação fiscal indisponível.')
                return methods[operation](payload)
            except ConnectorError as error:
                messages={'CURRENT_COMPANY_ELIGIBILITY_REQUIRED':'Atualize a atividade da empresa antes de consultar documentos fiscais.',
                          'FISCAL_CNPJ_REQUIRED':'Esta integração NF-e atende empresas com CNPJ e certificado A1. O provedor de CPF ainda não está disponível.',
                          'FISCAL_COOLDOWN_ACTIVE':'Aguarde o intervalo de consulta informado pela SEFAZ. O resultado anterior foi preservado.',
                          'FISCAL_PERIOD_INVALID':'Escolha um período de até um ano, encerrado até hoje.',
                          'FISCAL_AUTHORIZATION_REQUIRED':'Confirme a autorização de consulta desta empresa.'}
                raise AppError(messages.get(error.code,'Não foi possível concluir a operação fiscal. Confira a empresa, o certificado e o estado da consulta.')) from None
        if operation in {'repository.mapping.list','repository.mapping.save','repository.index.queue','repository.index.jobs','repository.index.resources','repository.index.run','repository.index.resume'}:
            return self.repository_operation(operation,payload)
        if operation=='repository.cloud.register':return self.repository_operation(operation,payload)
        if operation.startswith('repository.output.') and operation in {'repository.output.import','repository.output.packages','repository.output.review','repository.output.queue','repository.output.jobs','repository.output.run','repository.output.retry'}:
            return self.repository_operation(operation,payload)
        if operation in {'repository.list','repository.create','repository.browse','repository.document.queue','repository.queue.list','repository.documents','repository.preparation','repository.job.run','repository.job.retry'}:
            return self.repository_operation(operation,payload)
        if operation == "bootstrap":
            exact_keys(payload, set())
            return self.bootstrap()
        if operation in {"setup.save", "settings.save"}:
            return self._save_preferences(payload, setup=operation == "setup.save")
        if operation in {"demo.load", "demo.clear"}:
            exact_keys(payload, set())
            self.db.execute("UPDATE preferences SET demo_loaded=?, revision=revision+1 WHERE id=1", (int(operation == "demo.load"),))
            self.audit(operation, "synthetic-dataset")
            return self.bootstrap()
        if operation == "demo.validate":
            exact_keys(payload, set())
            if not self.preferences()["demo_loaded"]:
                raise AppError("Carregue a demonstração antes de conferir os exemplos.")
            data = self.dashboard(True, self.preferences()["default_year"])
            passed = validate_bank_balance(Money(minor_units=data["opening_minor"]), tuple(Money(minor_units=t["amount_minor"]) for t in data["transactions"]), Money(minor_units=data["closing_minor"]))
            self.audit(operation, "synthetic-dataset", "pass" if passed else "fail")
            return {"status": "PASS" if passed else "FAIL", "synthetic": True, "records": len(data["transactions"]),
                    "message": "Saldo inicial + cinco movimentos = saldo final. Exemplo sintético conferido pelo motor local."}
        if operation == "connector.install":
            return self.install_connector(payload)
        if operation in {"connector.toggle", "connector.configure", "connector.remove"}:
            return self.mutate_connector(operation, payload)
        if operation == "connector.test":
            return self.test_connector(payload)
        if operation == "alterdata.discover":
            return self.discover_alterdata(payload)
        if operation in {"source.profile.import", "source.profile.get", "source.eligibility.apply", "source.eligibility.invalidate", "source.directory", "source.companies", "source.context", "source.summary"}:
            return self.source_operation(operation, payload)
        if operation == "manifest.inspect":
            return self.inspect_manifest(payload)
        if operation == "profile.export":
            return self.export_profile(payload)
        if operation == "profile.import":
            return self.import_profile(payload)
        raise AppError("Esta operação não está disponível.")
