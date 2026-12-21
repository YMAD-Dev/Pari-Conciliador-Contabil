"""Contratos da engine; independentes de fornecedor e interface."""
from dataclasses import dataclass
from datetime import date
import re
from .accounting import ModelError, Provenance, require_id


@dataclass(frozen=True, kw_only=True)
class ReconciliationRequest:
    source_instance_id: str
    company_code: str
    years: tuple[int, ...]
    bank_accounts: tuple[str, ...] = ()

    def __post_init__(self):
        require_id(self.source_instance_id)
        require_id(self.company_code)
        if not self.years or len(self.years)>10 or tuple(sorted(set(self.years)))!=self.years:
            raise ModelError('Selecione até dez anos distintos em ordem crescente.')
        if any(type(y) is not int or not 1900<=y<=date.today().year for y in self.years):
            raise ModelError('Ano de conciliação inválido.')
        if len(set(self.bank_accounts))!=len(self.bank_accounts) or len(self.bank_accounts)>100:
            raise ModelError('Seleção de contas inválida.')
        for account in self.bank_accounts: require_id(account)


@dataclass(frozen=True, kw_only=True)
class ExtractedFact:
    id: str
    company_tax_id: str
    kind: str
    external_id: str
    occurred_on: date | None
    accrual_period: str | None
    bank_account: str | None
    amount_minor: int | None
    reference: str | None
    payload_json: str
    parser_version: str
    identity_state: str
    provenance: tuple[Provenance, ...]

    def __post_init__(self):
        require_id(self.id)
        if not re.fullmatch(r'\d{14}',self.company_tax_id) or not self.external_id:
            raise ModelError('Fato exige empresa e identidade documental.')
        if self.amount_minor is not None and (type(self.amount_minor) is not int or abs(self.amount_minor)>9007199254740991):
            raise ModelError('Valor exige centavos inteiros seguros.')
        if not self.provenance:
            raise ModelError('Fato exige origem verificável.')


@dataclass(frozen=True, kw_only=True)
class ReconciliationFinding:
    rule_id: str
    status: str
    bank_account: str | None
    period: str | None
    fact_ids: tuple[str, ...]
    message: str

    def __post_init__(self):
        require_id(self.rule_id)
        if self.status not in {'PASS','FAIL','PENDING','FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS'}:
            raise ModelError('Estado de conferência inválido.')
