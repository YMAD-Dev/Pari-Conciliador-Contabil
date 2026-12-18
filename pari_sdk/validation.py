"""Barreira de contratos para dados normalizados vindos de conectores."""
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from types import UnionType
from typing import get_args, get_origin, get_type_hints

from pari_models.accounting import CustomerEligibility, Entity, FiscalIdentity
from .contracts import ConnectorContext, ConnectorError, SyncPage


def require_permission(context: ConnectorContext, permission: str) -> None:
    """Impede operação do conector sem concessão explícita no escopo da instância."""
    if not permission or permission not in context.granted_permissions:
        raise ConnectorError(code="PERMISSION_NOT_GRANTED")


def _matches(value: object, annotation: object) -> bool:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is UnionType:
        return any(_matches(value, candidate) for candidate in args)
    if origin is tuple:
        if not isinstance(value, tuple):
            return False
        if len(args) == 2 and args[1] is Ellipsis:
            return all(_matches(item, args[0]) for item in value)
        return len(value) == len(args) and all(_matches(item, kind) for item, kind in zip(value, args))
    if annotation in (str, int, bool, date, datetime, type(None)):
        return type(value) is annotation
    if isinstance(annotation, type) and isinstance(value, annotation):
        if is_dataclass(value):
            hints = get_type_hints(type(value))
            return all(_matches(getattr(value, f.name), hints[f.name]) for f in fields(value))
        return True
    return False


def validate_sync_page(page: SyncPage, context: ConnectorContext) -> SyncPage:
    if not isinstance(page, SyncPage) or not _matches(page, SyncPage) or page.schema_version != "1.0.0":
        raise ConnectorError(code="INVALID_CANONICAL_RESPONSE")
    for record in page.records:
        if not isinstance(record, Entity) or record.organization_id != context.organization_id or record.company_id not in context.company_ids:
            raise ConnectorError(code="RECORD_OUTSIDE_AUTHORIZED_SCOPE")
        if any(p.instance_id != context.instance_id for p in record.provenance):
            raise ConnectorError(code="PROVENANCE_INSTANCE_MISMATCH")
    return page


def validate_eligibility_response(
    decisions: tuple[CustomerEligibility, ...],
    identities: tuple[FiscalIdentity, ...],
    *, provider_id: str,
    now: datetime,
) -> tuple[CustomerEligibility, ...]:
    """Exige uma resposta fresca, única e vinculada a cada identidade solicitada."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ConnectorError(code="INVALID_QUERY_TIME")
    if not provider_id or any(not identity.verified for identity in identities):
        raise ConnectorError(code="INVALID_ELIGIBILITY_QUERY")
    key = lambda item: (item.country, item.scheme, item.value)
    requested = tuple(map(key, identities))
    if len(set(requested)) != len(requested):
        raise ConnectorError(code="DUPLICATE_ELIGIBILITY_QUERY")
    indexed: dict[tuple[str, str, str], CustomerEligibility] = {}
    for decision in decisions:
        identity_key = key(decision.fiscal_identity)
        if (identity_key not in requested or identity_key in indexed or
                decision.provider_id != provider_id or not decision.fiscal_identity.verified or
                decision.checked_at > now or not decision.checked_at <= now < decision.valid_until):
            raise ConnectorError(code="INVALID_ELIGIBILITY_RESPONSE")
        indexed[identity_key] = decision
    if set(indexed) != set(requested):
        raise ConnectorError(code="INCOMPLETE_ELIGIBILITY_RESPONSE")
    return tuple(indexed[item] for item in requested)
