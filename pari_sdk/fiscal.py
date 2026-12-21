"""Validação delimitada dos XMLs recebidos por distribuição NF-e."""
from datetime import datetime
from decimal import Decimal
import re
from .contracts import ConnectorError

NS = {'n': 'http://www.portalfiscal.inf.br/nfe'}
SCHEMAS = {'resNFe_v1.01.xsd': 'summary', 'procNFe_v4.00.xsd': 'invoice',
           'procEventoNFe_v1.00.xsd': 'event', 'resEvento_v1.01.xsd': 'event-summary'}


def document_metadata(xml: bytes, schema: str, tax_id: str) -> dict:
    if not isinstance(xml, bytes) or len(xml) > 2 * 1024 * 1024 or schema not in SCHEMAS:
        raise ConnectorError(code='FISCAL_DOCUMENT_UNSUPPORTED')
    try:
        from defusedxml.ElementTree import fromstring
        root = fromstring(xml)
        local = root.tag.removeprefix('{http://www.portalfiscal.inf.br/nfe}')
        expected = {'summary': 'resNFe', 'invoice': 'nfeProc', 'event': 'procEventoNFe', 'event-summary': 'resEvento'}[SCHEMAS[schema]]
        if local != expected or not root.tag.startswith('{http://www.portalfiscal.inf.br/nfe}'):
            raise ValueError()
        key = root.findtext('.//n:chNFe', namespaces=NS)
        if key is None and local == 'nfeProc':
            info = root.find('n:NFe/n:infNFe', NS)
            key = info.attrib['Id'].removeprefix('NFe')
        if not key or not re.fullmatch(r'\d{44}', key):
            raise ValueError()
        # XML com protocolo deve concordar com a chave declarada no infNFe.
        if local == 'nfeProc' and root.find('n:NFe/n:infNFe', NS).attrib.get('Id') != 'NFe' + key:
            raise ValueError()
        # Resumos e eventos distribuídos não contêm necessariamente o destinatário.
        # A atribuição nesses casos deriva do canal autenticado e fica explícita.
        access_roles = []
        business_parties = {}
        accounting_scope = 'unverified'
        if local == 'nfeProc':
            business_parties = {role:(root.findtext(path+'/n:CNPJ',namespaces=NS) or root.findtext(path+'/n:CPF',namespaces=NS)) for role,path in {
                'issuer':'n:NFe/n:infNFe/n:emit',
                'recipient':'n:NFe/n:infNFe/n:dest'}.items()}
            access_roles = [role for role,identity in business_parties.items() if identity==tax_id]
            if root.findtext('n:NFe/n:infNFe/n:transp/n:transporta/n:CNPJ',namespaces=NS)==tax_id:
                access_roles.append('carrier')
            if any(item.text==tax_id for item in root.findall('n:NFe/n:infNFe/n:autXML/n:CNPJ',NS)):
                access_roles.append('authorized-xml')
            if not access_roles:
                raise ConnectorError(code='FISCAL_DOCUMENT_COMPANY_MISMATCH')
            accounting_scope = 'selected-company' if any(role in access_roles for role in ['issuer','recipient']) else 'third-party-access-only'
        issued = root.findtext('.//n:dhEmi', namespaces=NS) or root.findtext('.//n:dhEvento', namespaces=NS)
        issued_on = datetime.fromisoformat(issued.replace('Z', '+00:00')).date().isoformat() if issued else None
        total = root.findtext('.//n:ICMSTot/n:vNF', namespaces=NS) or root.findtext('n:vNF', namespaces=NS)
        minor = None
        if total is not None:
            if not re.fullmatch(r'\d{1,15}(?:\.\d{1,2})?',total):
                raise ValueError()
            number = Decimal(total)
            if not number.is_finite() or number < 0 or number * 100 != (number * 100).to_integral_value():
                raise ValueError()
            minor = int(number * 100)
            if minor > 9007199254740991:
                raise ValueError()  # O renderer não pode arredondar centavos ao decodificar JSON.
        return {'fiscal_key': key, 'kind': SCHEMAS[schema], 'issued_on': issued_on, 'total_minor': minor,
                'identity_state': ('xml-party-match' if accounting_scope=='selected-company' else 'xml-access-role-match') if local=='nfeProc' else 'authenticated-distribution',
                'access_roles':access_roles,'business_parties':business_parties,'accounting_scope':accounting_scope,
                'signature_state': 'unverified', 'accounting_state': 'not-reconciled'}
    except ConnectorError:
        raise
    except ImportError:
        raise ConnectorError(code='FISCAL_DEPENDENCIES_REQUIRED') from None
    except Exception:
        raise ConnectorError(code='FISCAL_DOCUMENT_INVALID') from None
