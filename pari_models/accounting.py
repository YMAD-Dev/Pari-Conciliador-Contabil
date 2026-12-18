"""Valores exatos, identidade estável e proveniência explícita."""
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
import re

SCHEMA_VERSION = "1.0.0"


class ModelError(ValueError):
    pass


def require_id(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise ModelError("Identificador inválido.")


@dataclass(frozen=True, kw_only=True)
class Money:
    minor_units: int
    currency: str = "BRL"

    def __post_init__(self) -> None:
        if type(self.minor_units) is not int:
            raise ModelError("Valor monetário exige centavos inteiros.")
        if not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ModelError("Moeda inválida.")


@dataclass(frozen=True, kw_only=True)
class Provenance:
    connector_id: str
    instance_id: str
    external_id: str
    source_document_id: str
    locator: str
    sha256: str
    observed_at: datetime
    source_version: str | None = None

    def __post_init__(self) -> None:
        for value in (self.connector_id, self.instance_id, self.source_document_id):
            require_id(value)
        if not self.external_id or not self.locator:
            raise ModelError("Origem e localizador são obrigatórios.")
        if not re.fullmatch(r"[a-f0-9]{64}", self.sha256):
            raise ModelError("Hash de origem inválido.")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ModelError("Data de origem exige fuso horário.")


@dataclass(frozen=True, kw_only=True)
class Entity:
    id: str
    organization_id: str
    company_id: str
    provenance: tuple[Provenance, ...]

    def __post_init__(self) -> None:
        for value in (self.id, self.organization_id, self.company_id):
            require_id(value)
        if not self.provenance or any(not isinstance(p, Provenance) for p in self.provenance):
            raise ModelError("Entidade exige proveniência verificável.")


@dataclass(frozen=True, kw_only=True)
class Organization:
    id: str
    name: str

    def __post_init__(self) -> None:
        require_id(self.id)
        if not self.name.strip():
            raise ModelError("Nome da organização obrigatório.")


@dataclass(frozen=True, kw_only=True)
class FiscalIdentity:
    country: str
    scheme: str
    value: str
    verified: bool

    def __post_init__(self) -> None:
        if not self.country or not self.scheme or not self.value:
            raise ModelError("Identidade fiscal incompleta.")
        if type(self.verified) is not bool:
            raise ModelError("Verificação fiscal deve ser explícita.")


@dataclass(frozen=True, kw_only=True)
class Company(Entity):
    name: str
    fiscal_identity: FiscalIdentity


class EligibilityStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    UNKNOWN = "unknown"


@dataclass(frozen=True, kw_only=True)
class CustomerEligibility:
    fiscal_identity: FiscalIdentity
    status: EligibilityStatus
    provider_id: str
    checked_at: datetime
    valid_until: datetime

    def __post_init__(self) -> None:
        require_id(self.provider_id)
        if not isinstance(self.status, EligibilityStatus):
            raise ModelError("Situação de elegibilidade inválida.")
        if any(t.tzinfo is None or t.utcoffset() is None for t in (self.checked_at, self.valid_until)):
            raise ModelError("Elegibilidade exige datas com fuso.")
        if self.valid_until <= self.checked_at:
            raise ModelError("Validade da elegibilidade inválida.")


@dataclass(frozen=True, kw_only=True)
class ChartOfAccounts(Entity):
    version: str


@dataclass(frozen=True, kw_only=True)
class AccountingAccount(Entity):
    chart_id: str
    code: str
    name: str
    active: bool


class EntrySide(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


@dataclass(frozen=True, kw_only=True)
class AccountingEntryComponent:
    account_id: str
    side: EntrySide
    amount: Money
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        require_id(self.account_id)
        if not isinstance(self.side, EntrySide) or not isinstance(self.amount, Money) or self.amount.minor_units <= 0:
            raise ModelError("Componente exige lado contábil e valor positivo.")
        if not self.evidence_ids:
            raise ModelError("Componente exige evidências.")
        for value in self.evidence_ids:
            require_id(value)


@dataclass(frozen=True, kw_only=True)
class AccountingEntry(Entity):
    posting_date: date
    accrual_period: str
    components: tuple[AccountingEntryComponent, ...]
    bank_transaction_ids: tuple[str, ...] = ()
    existing_entry_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class TrialBalance(Entity):
    period: str
    balances: tuple[tuple[str, Money], ...]


@dataclass(frozen=True, kw_only=True)
class GeneralLedger(Entity):
    account_id: str
    entry_ids: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class BankAccount(Entity):
    institution: str
    branch: str
    number: str
    currency: str


@dataclass(frozen=True, kw_only=True)
class BankTransaction(Entity):
    bank_account_id: str
    booked_on: date
    amount: Money
    description: str
    occurrence_id: str


@dataclass(frozen=True, kw_only=True)
class FinancialTitle(Entity):
    amount: Money
    due_on: date
    direction: str


@dataclass(frozen=True, kw_only=True)
class Payment(Entity):
    amount: Money
    paid_on: date
    bank_transaction_id: str


@dataclass(frozen=True, kw_only=True)
class Settlement(Entity):
    title_id: str
    payment_id: str
    amount: Money


@dataclass(frozen=True, kw_only=True)
class Provision(Entity):
    title_id: str
    accounting_entry_id: str
    accrual_period: str


@dataclass(frozen=True, kw_only=True)
class Tax(Entity):
    kind: str
    amount: Money
    included_in_total: bool


@dataclass(frozen=True, kw_only=True)
class Withholding(Entity):
    tax_id: str
    amount: Money
    obligation_id: str


@dataclass(frozen=True, kw_only=True)
class FiscalDocumentItem:
    id: str
    description: str
    total: Money
    tax_ids: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class FiscalDocument(Entity):
    document_type: str
    fiscal_key: str
    issued_on: date
    total: Money
    items: tuple[FiscalDocumentItem, ...]
    status: str


@dataclass(frozen=True, kw_only=True)
class PayrollRecord(Entity):
    employee_ref: str
    accrual_period: str
    documented_components: tuple[AccountingEntryComponent, ...]
    detail_status: str


@dataclass(frozen=True, kw_only=True)
class SourceDocument(Entity):
    repository_id: str
    resource_id: str
    media_type: str
    sha256: str
    version: str | None


@dataclass(frozen=True, kw_only=True)
class Evidence(Entity):
    source_document_id: str
    locator: str
    rule_version: str


@dataclass(frozen=True, kw_only=True)
class ValidationResult:
    rule_id: str
    status: str
    evidence_ids: tuple[str, ...]
    message: str

    def __post_init__(self) -> None:
        require_id(self.rule_id)
        if self.status not in {"PASS", "FAIL", "PENDING", "WAIVED_AUTHORIZED"}:
            raise ModelError("Resultado de validação inválido.")


@dataclass(frozen=True, kw_only=True)
class Reconciliation(Entity):
    fiscal_period: str
    entry_ids: tuple[str, ...]
    validation_results: tuple[ValidationResult, ...]
    accounting_status: str


@dataclass(frozen=True, kw_only=True)
class WorkflowExecution(Entity):
    reconciliation_id: str
    phase: str
    status: str
    rule_version: str


@dataclass(frozen=True, kw_only=True)
class ExportPackage(Entity):
    reconciliation_id: str
    schema_version: str
    revision: int
    manifest_sha256: str
    accounting_status: str
    delivery_status: str
