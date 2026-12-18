from datetime import datetime

from pari_models.accounting import (
    AccountingEntry, Company, CustomerEligibility, EligibilityStatus,
    EntrySide, Money, ValidationResult,
)


def validate_entry(entry: AccountingEntry) -> ValidationResult:
    components = entry.components
    valid = len(components) >= 2 and len({c.amount.currency for c in components}) == 1
    debit = sum(c.amount.minor_units for c in components if c.side == EntrySide.DEBIT)
    credit = sum(c.amount.minor_units for c in components if c.side == EntrySide.CREDIT)
    valid = valid and debit == credit and debit > 0
    valid = valid and len(set(entry.bank_transaction_ids)) == len(entry.bank_transaction_ids)
    return ValidationResult(rule_id="balanced-entry-v1", status="PASS" if valid else "FAIL",
                            evidence_ids=tuple(sorted({e for c in components for e in c.evidence_ids})),
                            message="Partidas balanceadas." if valid else "Partidas inválidas, moedas distintas ou movimento bancário repetido.")


def validate_bank_balance(opening: Money | None, movements: tuple[Money, ...], closing: Money | None) -> bool:
    if opening is None or closing is None:
        return False
    if any(m.currency != opening.currency for m in (*movements, closing)):
        return False
    return opening.minor_units + sum(m.minor_units for m in movements) == closing.minor_units


def eligible_companies(companies: tuple[Company, ...], decisions: tuple[CustomerEligibility, ...],
                       *, provider_id: str, now: datetime) -> tuple[Company, ...]:
    """Interseção por identidade verificada; desconhecido, expirado e ambíguo bloqueiam."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Data de consulta exige fuso horário.")
    result = []
    for company in companies:
        identity = company.fiscal_identity
        if not identity.verified:
            continue
        matches = [d for d in decisions if d.provider_id == provider_id and
                   d.fiscal_identity.verified and
                   (d.fiscal_identity.country, d.fiscal_identity.scheme, d.fiscal_identity.value) ==
                   (identity.country, identity.scheme, identity.value) and d.checked_at <= now < d.valid_until]
        if len(matches) == 1 and matches[0].status == EligibilityStatus.ACTIVE:
            result.append(company)
    return tuple(result)
