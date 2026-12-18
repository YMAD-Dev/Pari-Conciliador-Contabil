"""Adaptador financeiro somente leitura para a API Nibo Gestão Financeira."""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
from typing import Mapping

from pari_models.accounting import FinancialTitle, Money, Provenance
from ..contracts import (
    AuthorizedJsonTransport, ConnectorContext, ConnectorError, CredentialRef,
    HealthStatus, JsonValue, SyncPage,
)
from ..validation import require_permission, validate_sync_page

NIBO_ORIGIN = "https://api.nibo.com.br"
NIBO_SCHEDULES_PATH = "/empresas/v1/schedules"
NIBO_CREDENTIAL_HEADER = "ApiToken"
NIBO_PERMISSION = "financial.read"
NIBO_CAPABILITY = "financial.titles.read"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class NiboFinancialConnector:
    """Lê títulos financeiros usando referência de cofre e transporte controlado pelo host.

    O adaptador não recebe nem armazena o token. O host deve resolver a referência
    apenas no canal seguro, fixar o egress ao origin informado, bloquear redirects
    para outra origem e aplicar timeout/limite de corpo.
    """

    def __init__(self, transport: AuthorizedJsonTransport, *, page_size: int = 100,
                 timeout_seconds: float = 10.0) -> None:
        if type(page_size) is not int or not 1 <= page_size <= 500:
            raise ValueError("O tamanho da página deve estar entre 1 e 500.")
        if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 60:
            raise ValueError("O timeout deve estar entre 0 e 60 segundos.")
        self._transport = transport
        self._page_size = page_size
        self._timeout_seconds = float(timeout_seconds)

    @staticmethod
    def _credential(context: ConnectorContext) -> CredentialRef:
        require_permission(context, NIBO_PERMISSION)
        if len(context.credential_refs) != 1:
            raise ConnectorError(code="CREDENTIAL_REFERENCE_REQUIRED")
        return context.credential_refs[0]

    def _read_page(self, context: ConnectorContext, *, skip: int, top: int) -> Mapping[str, JsonValue]:
        credential = self._credential(context)
        try:
            response = self._transport.get_json(
                context, credential=credential, credential_header=NIBO_CREDENTIAL_HEADER,
                origin=NIBO_ORIGIN, path=NIBO_SCHEDULES_PATH,
                query={"$orderby": "dueDate", "$skip": str(skip), "$top": str(top)},
                timeout_seconds=self._timeout_seconds, max_response_bytes=MAX_RESPONSE_BYTES,
            )
        except ConnectorError:
            raise
        except Exception:
            raise ConnectorError(code="UPSTREAM_UNAVAILABLE", retryable=True) from None
        if not isinstance(response, Mapping):
            raise ConnectorError(code="INVALID_UPSTREAM_RESPONSE")
        items = response.get("items")
        if not isinstance(items, list) or any(not isinstance(item, Mapping) for item in items):
            raise ConnectorError(code="INVALID_UPSTREAM_RESPONSE")
        return response

    def test_connection(self, context: ConnectorContext) -> HealthStatus:
        if len(context.company_ids) != 1:
            raise ConnectorError(code="COMPANY_SCOPE_MUST_BE_EXPLICIT")
        response = self._read_page(context, skip=0, top=1)
        self._normalize_items(response, context)
        return HealthStatus(status="available", code="NIBO_READ_OK")

    def health(self, context: ConnectorContext) -> HealthStatus:
        return self.test_connection(context)

    def synchronize(self, context: ConnectorContext, *, capability: str,
                    cursor: str | None) -> SyncPage:
        if capability != NIBO_CAPABILITY:
            raise ConnectorError(code="UNSUPPORTED_CAPABILITY")
        if len(context.company_ids) != 1:
            raise ConnectorError(code="COMPANY_SCOPE_MUST_BE_EXPLICIT")
        if cursor is None:
            skip = 0
        elif re.fullmatch(r"[0-9]{1,12}", cursor):
            skip = int(cursor)
        else:
            raise ConnectorError(code="INVALID_CURSOR")
        response = self._read_page(context, skip=skip, top=self._page_size)
        items = self._normalize_items(response, context)
        next_cursor = str(skip + len(items)) if len(items) == self._page_size else None
        page = SyncPage(records=tuple(items), next_cursor=next_cursor)
        return validate_sync_page(page, context)

    def normalize(self, record: Mapping[str, JsonValue], context: ConnectorContext) -> FinancialTitle:
        if len(context.company_ids) != 1:
            raise ConnectorError(code="COMPANY_SCOPE_MUST_BE_EXPLICIT")
        schedule_id = record.get("scheduleId")
        schedule_type = record.get("type")
        raw_date = record.get("dueDate")
        raw_value = record.get("value")
        if not isinstance(schedule_id, str) or not schedule_id.strip():
            raise ConnectorError(code="INVALID_NIBO_SCHEDULE_ID")
        if not isinstance(schedule_type, str) or schedule_type.lower() not in {"debit", "credit"}:
            raise ConnectorError(code="INVALID_NIBO_SCHEDULE_TYPE")
        if not isinstance(raw_date, str):
            raise ConnectorError(code="INVALID_NIBO_DUE_DATE")
        try:
            due_on = date.fromisoformat(raw_date)
        except ValueError:
            raise ConnectorError(code="INVALID_NIBO_DUE_DATE") from None
        amount = self._amount(raw_value)
        try:
            canonical = json.dumps(dict(record), ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            raise ConnectorError(code="INVALID_NIBO_SCHEDULE") from None
        digest = hashlib.sha256(canonical).hexdigest()
        stable_id = hashlib.sha256(schedule_id.encode("utf-8")).hexdigest()
        company_id = next(iter(context.company_ids))
        return FinancialTitle(
            id=f"nibo-{stable_id}", organization_id=context.organization_id,
            company_id=company_id,
            provenance=(Provenance(
                connector_id="nibo-finance", instance_id=context.instance_id,
                external_id=schedule_id, source_document_id=f"nibo-src-{stable_id[:32]}",
                locator=f"schedules/{schedule_id}", sha256=digest,
                observed_at=datetime.now(timezone.utc), source_version="nibo-finance-api-v1",
            ),),
            amount=Money(minor_units=amount), due_on=due_on,
            direction="payable" if schedule_type.lower() == "debit" else "receivable",
        )

    def _normalize_items(self, response: Mapping[str, JsonValue],
                         context: ConnectorContext) -> list[FinancialTitle]:
        items = response.get("items")
        if not isinstance(items, list):
            raise ConnectorError(code="INVALID_UPSTREAM_RESPONSE")
        normalized = [self.normalize(item, context) for item in items if isinstance(item, Mapping)]
        external_ids = [item.provenance[0].external_id for item in normalized]
        if len(external_ids) != len(set(external_ids)):
            raise ConnectorError(code="DUPLICATE_UPSTREAM_RECORD")
        return normalized

    @staticmethod
    def _amount(value: JsonValue) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ConnectorError(code="INVALID_NIBO_AMOUNT")
        try:
            amount = Decimal(str(value))
            cents = amount * 100
            if not amount.is_finite() or cents != cents.to_integral_value() or amount <= 0:
                raise ConnectorError(code="INVALID_NIBO_AMOUNT")
            return int(cents)
        except (InvalidOperation, ValueError, OverflowError):
            raise ConnectorError(code="INVALID_NIBO_AMOUNT") from None
