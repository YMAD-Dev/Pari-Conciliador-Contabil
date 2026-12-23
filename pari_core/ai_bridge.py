"""Preparação local de propostas tipadas; não executa ferramentas ou modelos."""
from dataclasses import asdict
import re
import unicodedata

from pari_models.reconciliation import ReconciliationRequest


def normalized_name(value: str) -> str:
    folded = unicodedata.normalize('NFKD', value.casefold())
    return ' '.join(re.findall(r'[a-z0-9]+', ''.join(c for c in folded if not unicodedata.combining(c))))


class AiBridge:
    """Interpreta campos de um adaptador sem conferir autoridade a seu conteúdo.

    A empresa é resolvida no cadastro local. Retornar uma proposta pronta não
    inicia workflow nem substitui a decisão de consulta fiscal do responsável.
    """

    def __init__(self, app):
        self.app = app

    def prepare(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or not {'company_query', 'years'} <= payload.keys() or set(payload) - {'company_query', 'years', 'source_instance_id'}:
            raise ValueError('Informe a empresa e os exercícios da proposta.')
        query = payload['company_query']
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200 or any(unicodedata.category(c).startswith('C') for c in query):
            raise ValueError('Informe um nome, código ou CNPJ válido para a empresa.')
        normalized = normalized_name(query)
        if not normalized:
            raise ValueError('Informe um nome, código ou CNPJ válido para a empresa.')
        if not isinstance(payload['years'], list):
            raise ValueError('Informe os exercícios como uma lista de anos.')
        # O mesmo contrato da engine e do workflow valida inclusive bool/float e
        # anos futuros; um adaptador não pode ampliar esse domínio.
        years = ReconciliationRequest(source_instance_id='proposal', company_code='proposal', years=tuple(payload['years'])).years
        sources = [i for i in self.app.instances() if i['enabled'] and i['connector_id'] == 'alterdata.postgres']
        if 'source_instance_id' in payload:
            source_id = payload['source_instance_id']
            if not isinstance(source_id, str) or not any(i['id'] == source_id for i in sources):
                raise ValueError('Escolha uma fonte contábil habilitada.')
            sources = [i for i in sources if i['id'] == source_id]
        query_words = set(normalized.split())
        tax_query = re.sub(r'[.\s/\-]', '', query.strip())
        matches = []
        for source in sources:
            for company in self.app.source_context.companies(source['id']):
                name = normalized_name(company['name'])
                if not (company['external_id'] == query.strip() or
                        len(tax_query) == 14 and tax_query.isascii() and tax_query.isdigit() and company['tax_id'] == tax_query or
                        query_words <= set(name.split())):
                    continue
                # Nenhum perfil, caminho, credencial, contexto SQL ou mensagem
                # de provedor entra na proposta que um futuro modelo consumirá.
                matches.append({'source_instance_id': source['id'], 'company_code': company['external_id'],
                    'name': company['name'], 'eligible': bool(company['eligible'])})
        matches.sort(key=lambda c: (c['name'], c['source_instance_id'], c['company_code']))
        result = {'status': 'not_found', 'candidates': matches[:20], 'candidate_count': len(matches),
                  'request': None, 'fiscal_authorization_required': True, 'execution_started': False}
        if len(matches) > 20:
            result['status'] = 'needs_refinement'
        elif len(matches) > 1:
            result['status'] = 'needs_selection'
        elif matches:
            candidate = matches[0]
            if candidate['eligible']:
                request = ReconciliationRequest(source_instance_id=candidate['source_instance_id'],
                    company_code=candidate['company_code'], years=years)
                result.update(status='ready', request={**asdict(request),
                    'years': list(request.years), 'bank_accounts': list(request.bank_accounts)})
            else:
                result['status'] = 'needs_activity'
        return result
