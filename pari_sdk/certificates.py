"""Provedores de certificados e senhas: o consumidor recebe apenas referências."""
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import re
import zipfile

from .contracts import ConnectorContext, ConnectorError, CredentialRef, HealthStatus


@dataclass(frozen=True, kw_only=True)
class CertificateBinding:
    organization_id: str
    instance_id: str
    company_id: str
    tax_id: str
    certificate: CredentialRef
    valid_from: datetime
    valid_until: datetime
    password: CredentialRef | None = None


class BoundCertificateProvider:
    def __init__(self, bindings):
        self.bindings = tuple(bindings)

    def _allowed(self, context, binding):
        return (binding.organization_id == context.organization_id
                and binding.instance_id == context.instance_id
                and binding.company_id in context.company_ids
                and 'certificates.use' in context.granted_permissions
                and binding.certificate in context.credential_refs)

    def resolve(self, context, identity):
        if not identity.verified or identity.country != 'BR' or identity.scheme != 'CNPJ':
            raise ConnectorError(code='CERTIFICATE_IDENTITY_REQUIRED')
        matches = [b for b in self.bindings if b.tax_id == identity.value and self._allowed(context, b)]
        if len(matches) != 1:
            raise ConnectorError(code='CERTIFICATE_BINDING_REQUIRED')
        binding = matches[0]
        if not binding.valid_from <= datetime.now(timezone.utc) < binding.valid_until:
            raise ConnectorError(code='CERTIFICATE_OUTSIDE_VALIDITY')
        return binding.certificate

    def resolve_password(self, context, certificate):
        matches = [b for b in self.bindings if b.certificate == certificate and self._allowed(context, b)]
        if (len(matches) != 1 or not matches[0].valid_from <= datetime.now(timezone.utc) < matches[0].valid_until
                or matches[0].password is None or matches[0].password not in context.credential_refs):
            raise ConnectorError(code='CERTIFICATE_BINDING_REQUIRED')
        return matches[0].password

    def health(self, context):
        return HealthStatus(status='available', code='BOUND_REFERENCES_ONLY')

    test_connection = health


def spreadsheet_password(content: bytes, *, tax_id: str, workbook_password: str | None,
                         sheet: str | None, identity_column: str, password_column: str) -> str:
    """Usa somente a senha fornecida. Sem recuperação ou remoção de proteção.

    O resultado pertence exclusivamente ao broker nativo, que o grava no Cofre.
    Fórmulas, links externos e macros não são executados nem usados como senha.
    """
    if not isinstance(content, bytes) or len(content) > 16 * 1024 * 1024 or not re.fullmatch(r'\d{14}', tax_id):
        raise ConnectorError(code='PASSWORD_WORKBOOK_INVALID')
    try:
        import msoffcrypto
        from openpyxl import load_workbook
        source = BytesIO(content)
        if not zipfile.is_zipfile(source):
            office = msoffcrypto.OfficeFile(source)
            if not workbook_password:
                raise ConnectorError(code='WORKBOOK_PASSWORD_REQUIRED')
            office.load_key(password=workbook_password, verify_password=True)
            opened = BytesIO()
            office.decrypt(opened, verify_integrity=True)
            if opened.tell() > 32 * 1024 * 1024:
                raise ConnectorError(code='PASSWORD_WORKBOOK_TOO_LARGE')
            source = opened
        source.seek(0)
        with zipfile.ZipFile(source) as archive:
            if len(archive.infolist()) > 2000 or sum(i.file_size for i in archive.infolist()) > 32 * 1024 * 1024:
                raise ConnectorError(code='PASSWORD_WORKBOOK_TOO_LARGE')
            if any('vbaProject' in i.filename for i in archive.infolist()):
                raise ConnectorError(code='PASSWORD_WORKBOOK_MACROS_BLOCKED')
        source.seek(0)
        workbook = load_workbook(source, read_only=True, data_only=False, keep_links=False)
        try:
            page = workbook[sheet] if sheet else workbook.worksheets[0]
            rows = page.iter_rows(max_row=10001, max_col=100, values_only=True)
            header = next(rows)
            if header.count(identity_column) != 1 or header.count(password_column) != 1 or identity_column == password_column:
                raise ConnectorError(code='PASSWORD_WORKBOOK_COLUMNS_REQUIRED')
            identity_index, password_index = header.index(identity_column), header.index(password_column)
            matches = []
            for number, row in enumerate(rows, 2):
                if number > 10000:
                    raise ConnectorError(code='PASSWORD_WORKBOOK_TOO_LARGE')
                identity = row[identity_index]
                if isinstance(identity, str) and re.sub(r'[./\s-]', '', identity) == tax_id:
                    value = row[password_index]
                    if not isinstance(value, str) or not value or value.startswith('=') or len(value) > 1024:
                        raise ConnectorError(code='PASSWORD_WORKBOOK_VALUE_INVALID')
                    matches.append(value)
            if len(matches) != 1:
                raise ConnectorError(code='PASSWORD_WORKBOOK_UNIQUE_MATCH_REQUIRED')
            return matches[0]
        finally:
            workbook.close()
    except ConnectorError:
        raise
    except ImportError:
        raise ConnectorError(code='FISCAL_DEPENDENCIES_REQUIRED') from None
    except Exception:
        raise ConnectorError(code='PASSWORD_WORKBOOK_OPEN_FAILED') from None


class ProtectedSpreadsheetPasswordProvider:
    """Resolve uma senha através de leitores autorizados e retorna a referência."""
    def __init__(self, *, certificate_provider, workbook_reader, workbook_password_reader, store_reference, mapping):
        self.certificates = certificate_provider
        self.read_workbook = workbook_reader
        self.read_password = workbook_password_reader
        self.store = store_reference
        self.mapping = mapping

    def resolve_password(self, context, certificate):
        matches = [b for b in self.certificates.bindings if b.certificate == certificate and self.certificates._allowed(context, b)]
        if len(matches)!=1 or not matches[0].valid_from <= datetime.now(timezone.utc) < matches[0].valid_until:
            raise ConnectorError(code='CERTIFICATE_BINDING_REQUIRED')
        binding = matches[0]
        password = spreadsheet_password(self.read_workbook(context), tax_id=binding.tax_id,
                                        workbook_password=self.read_password(context), **self.mapping)
        reference=self.store(context, certificate, password)
        if not isinstance(reference,CredentialRef):
            raise ConnectorError(code='PASSWORD_REFERENCE_REQUIRED')
        return reference

    def health(self, context):
        return HealthStatus(status='available', code='EXPLICIT_WORKBOOK_MAPPING_REQUIRED')

    test_connection = health
