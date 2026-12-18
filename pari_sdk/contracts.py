from dataclasses import dataclass, field
from enum import StrEnum
from typing import Mapping, Protocol, Sequence

from pari_models.accounting import Company, CustomerEligibility, Entity, FiscalIdentity, require_id

type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]


class ConnectorCategory(StrEnum):
    ACCOUNTING = "accounting"
    COMPANY_DIRECTORY = "company-directory"
    CUSTOMER_ELIGIBILITY = "customer-eligibility"
    FINANCIAL = "financial"
    BANKING = "banking"
    DOCUMENT_REPOSITORY = "document-repository"
    OUTPUT_REPOSITORY = "output-repository"
    FISCAL = "fiscal"
    CERTIFICATE = "certificate"
    CERTIFICATE_PASSWORD = "certificate-password"
    PAYROLL = "payroll"
    AI = "ai"
    NOTIFICATION = "notification"
    ACCOUNTING_EXPORT = "accounting-export"


@dataclass(frozen=True, kw_only=True)
class ConnectorError(Exception):
    code: str
    retryable: bool = False

    def __str__(self) -> str:
        return f"Conector: {self.code}. Consulte o diagnóstico sanitizado."


@dataclass(frozen=True, kw_only=True)
class CredentialRef:
    id: str

    def __post_init__(self) -> None:
        require_id(self.id)


@dataclass(frozen=True, kw_only=True)
class ConnectorContext:
    organization_id: str
    company_ids: frozenset[str]
    instance_id: str
    granted_permissions: frozenset[str]
    credential_refs: tuple[CredentialRef, ...] = ()

    def __post_init__(self) -> None:
        require_id(self.organization_id)
        require_id(self.instance_id)
        for company in self.company_ids:
            require_id(company)


@dataclass(frozen=True, kw_only=True)
class HealthStatus:
    status: str
    code: str


@dataclass(frozen=True, kw_only=True)
class AuditEvent:
    event_id: str
    operation: str
    organization_id: str
    company_id: str
    instance_id: str
    outcome: str
    correlation_id: str


@dataclass(frozen=True, kw_only=True)
class SyncPage:
    records: tuple[Entity, ...]
    next_cursor: str | None
    schema_version: str = "1.0.0"


class Connector(Protocol):
    def test_connection(self, context: ConnectorContext) -> HealthStatus: ...
    def health(self, context: ConnectorContext) -> HealthStatus: ...


class SynchronizingConnector(Connector, Protocol):
    def synchronize(self, context: ConnectorContext, *, capability: str, cursor: str | None) -> SyncPage: ...
    def normalize(self, record: Mapping[str, JsonValue], context: ConnectorContext) -> Entity: ...


class AccountingSystemConnector(SynchronizingConnector, Protocol): ...
class FinancialSystemConnector(SynchronizingConnector, Protocol): ...
class BankingSystemConnector(SynchronizingConnector, Protocol): ...
class FiscalDocumentProvider(SynchronizingConnector, Protocol): ...
class PayrollProvider(SynchronizingConnector, Protocol): ...


class CompanyDirectoryProvider(Connector, Protocol):
    def list_companies(self, context: ConnectorContext, *, cursor: str | None) -> Sequence[Company]: ...


class CustomerEligibilityProvider(Connector, Protocol):
    def check_eligibility(self, context: ConnectorContext, identities: Sequence[FiscalIdentity]) -> Sequence[CustomerEligibility]: ...


@dataclass(frozen=True, kw_only=True)
class RepositoryResource:
    repository_id: str
    resource_id: str
    name: str
    size: int
    version: str | None = None
    etag: str | None = None
    sha256: str | None = None


@dataclass(frozen=True, kw_only=True)
class RepositoryPage:
    resources: tuple[RepositoryResource, ...]
    next_cursor: str | None = None
    delta_cursor: str | None = None


class DocumentRepositoryConnector(Connector, Protocol):
    def browse(self, context: ConnectorContext, *, folder_id: str | None, cursor: str | None) -> RepositoryPage: ...
    def download(self, context: ConnectorContext, resource_id: str, *, expected_etag: str | None) -> bytes: ...


@dataclass(frozen=True, kw_only=True)
class DeliveryReceipt:
    destination_id: str
    resource_id: str
    version: str | None
    sha256: str
    verified: bool


class OutputRepositoryConnector(Connector, Protocol):
    def deliver(self, context: ConnectorContext, *, package_id: str, idempotency_key: str,
                files: Mapping[str, bytes], expected_version: str | None) -> DeliveryReceipt: ...
    def verify_delivery(self, context: ConnectorContext, receipt: DeliveryReceipt) -> bool: ...


class CertificateProvider(Connector, Protocol):
    def resolve(self, context: ConnectorContext, identity: FiscalIdentity) -> CredentialRef: ...


class CertificatePasswordProvider(Connector, Protocol):
    def resolve_password(self, context: ConnectorContext, certificate: CredentialRef) -> CredentialRef: ...


class AIProvider(Connector, Protocol):
    def complete(self, context: ConnectorContext, *, request: Mapping[str, JsonValue]) -> Mapping[str, JsonValue]: ...


class NotificationProvider(Connector, Protocol):
    def notify(self, context: ConnectorContext, *, event: Mapping[str, JsonValue]) -> str: ...


class AccountingExportProvider(Connector, Protocol):
    def export(self, context: ConnectorContext, *, entries: Sequence[Entity]) -> Mapping[str, bytes]: ...


class CredentialBroker(Protocol):
    """Implementação do SO pendente; SDK nunca retorna o segredo ao core/IA."""
    def authorize_reference(self, reference: CredentialRef, *, instance_id: str, operation: str) -> bool: ...


class AuthorizedJsonTransport(Protocol):
    """Host transport resolves a vault reference without exposing the secret to a connector."""
    def get_json(self, context: ConnectorContext, *, credential: CredentialRef,
                 credential_header: str, origin: str, path: str,
                 query: Mapping[str, str], timeout_seconds: float,
                 max_response_bytes: int) -> Mapping[str, JsonValue]: ...


@dataclass(frozen=True, kw_only=True)
class DeploymentProfile:
    schema_version: str
    id: str
    connector_instances: tuple[str, ...]
    accounting_instance: str
    eligibility_instance: str | None
    input_repositories: tuple[str, ...]
    output_repositories: tuple[str, ...]
    credential_refs: tuple[CredentialRef, ...] = field(default=(), repr=False)
