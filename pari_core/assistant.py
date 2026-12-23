"""Sessões locais e propostas aprováveis do assistente; sem autoridade do modelo."""
from datetime import datetime, timedelta, timezone
import json
import hashlib
import re
from uuid import uuid4

from pari_models.reconciliation import ReconciliationRequest
from .ai_bridge import normalized_name


def now():
    return datetime.now(timezone.utc).isoformat()


def safe_message(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 2000 or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise ValueError('Escreva um pedido de até 2.000 caracteres.')
    if re.search(r'(?i)(?:sk-[a-z0-9_-]{12,}|bearer\s+\S+|(?:senha|password|api[_ -]?key|token)\s*[:=]\s*\S+|postgres(?:ql)?://)', value):
        raise ValueError('Use o Cofre para credenciais. Retire o segredo do pedido.')
    return value.strip()


def interpret_local(text, previous=None):
    """Gramática local explícita para conciliação; não se apresenta como LLM."""
    text = safe_message(text)
    normalized = normalized_name(text)
    if not re.search(r'\b(concili\w*|conferir|conferencia)\b', normalized) and not previous:
        return {'company_query': None, 'years': [], 'message': 'Peça uma conciliação, por exemplo: Concilie a Empresa Exemplo de 2024 e 2025.'}
    years = [int(y) for y in re.findall(r'(?<!\d)(?:19|20|21)\d{2}(?!\d)', text)]
    interval = re.search(r'(?<!\d)((?:19|20|21)\d{2})\s*(?:a|até|ate|-)\s*((?:19|20|21)\d{2})(?!\d)', text, re.I)
    if interval:
        start, end = map(int, interval.groups())
        if end < start or end - start >= 10:
            raise ValueError('Escolha um intervalo de até dez anos em ordem crescente.')
        years.extend(range(start, end + 1))
    command = re.sub(r'(?i)^\s*(?:eu\s+)?(?:quero|preciso(?:\s+de)?|gostaria\s+de|pode|poderia|solicito)\s+(?:(?:fazer|realizar)\s+)?', '', text)
    company = re.split(r'(?<!\d)(?:19|20|21)\d{2}(?!\d)', command, maxsplit=1)[0]
    company = re.sub(r'(?i)^\s*(?:por favor[, ]*)?(?:faça\s+(?:a\s+)?)?(?:a\s+)?(?:concilie|conciliar|conciliação(?:\s+bancária)?|conferir|conferência)\s*', '', company)
    company = re.sub(r'(?i)^(?:(?:a|o|da|do)\s+)?(?:empresa\s+)?', '', company).strip()
    if years:
        company = re.sub(r'(?i)\s+(?:(?:nos?|dos?|os?|para|de|em)\s+)?(?:anos?|exercícios?|exercicios?)(?:\s+de)?\s*$', '', company)
        company = re.sub(r'(?i)\s+(?:nos?|dos?|para|de|em)\s*$', '', company)
    company = company.strip(' .,;:')
    if normalized_name(company) in {'nos anos', 'os anos', 'anos', 'em', 'de', 'para', 'no ano', 'ano'}:
        company = ''
    if previous and not re.search(r'\b(concili\w*|conferir|conferencia)\b', normalized):
        company = previous.get('company_query') if years else text.strip(' .')
    company = company or (previous or {}).get('company_query')
    years = sorted(set(years)) or (previous or {}).get('years', [])
    if years:
        ReconciliationRequest(source_instance_id='proposal', company_code='proposal', years=tuple(years))
    return {'company_query': company, 'years': years,
        'message': 'Qual empresa deseja conciliar?' if not company else 'Quais anos deseja conciliar?' if not years else ''}


class AssistantService:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS ai_sessions (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, revision INTEGER NOT NULL,
            state TEXT NOT NULL, intent_json TEXT NOT NULL, proposal_json TEXT,
            workflow_id TEXT, approval_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES ai_sessions(id),
            role TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL
          );
        ''')

    @staticmethod
    def keys(p, required, optional=frozenset()):
        if not isinstance(p, dict) or not required <= p.keys() or set(p) - required - optional:
            raise ValueError('Campos do assistente inválidos.')

    def row(self, identifier):
        if not isinstance(identifier, str) or not re.fullmatch(r'[a-f0-9-]{36}', identifier):
            raise ValueError('Sessão inválida.')
        row = self.db.execute('SELECT * FROM ai_sessions WHERE id=?', (identifier,)).fetchone()
        if not row:
            raise ValueError('Sessão indisponível.')
        return dict(row)

    def create(self, p):
        self.keys(p, set())
        if self.db.execute('SELECT count(*) FROM ai_sessions').fetchone()[0] >= 1000:
            raise ValueError('Limite de sessões atingido.')
        identifier, stamp = str(uuid4()), now()
        self.db.execute("INSERT INTO ai_sessions VALUES(?,?,1,'draft','{}',NULL,NULL,NULL,?,?)",
            (identifier, 'Nova conversa', stamp, stamp))
        return {'id': identifier}

    def snapshot(self, p):
        self.keys(p, set(), {'id'})
        sessions = [dict(r) for r in self.db.execute('SELECT id,title,state,revision,updated_at FROM ai_sessions ORDER BY updated_at DESC LIMIT 100')]
        if 'id' not in p:
            return {'sessions': sessions, 'selected': None, 'messages': [], 'activity': None}
        row = self.row(p['id'])
        selected = {key: row[key] for key in ['id', 'title', 'state', 'revision', 'workflow_id']}
        selected['proposal'] = json.loads(row['proposal_json']) if row['proposal_json'] else None
        intent = json.loads(row['intent_json'])
        selected['years'] = intent.get('years', [])
        messages = [dict(r) for r in self.db.execute('SELECT role,text,created_at FROM ai_messages WHERE session_id=? ORDER BY id DESC LIMIT 100', (row['id'],))][::-1]
        activity = None
        if row['workflow_id']:
            run = self.app.workflow.row(row['workflow_id'])
            # Campos públicos delimitados. Nunca devolver checkpoint ou request privado.
            activity = {'id': run['id'], 'state': run['state'], 'revision': run['revision'],
                'nodes': [{'label': n['label'], 'state': n['state']} for n in self.app.workflow.nodes(run['id'])],
                'events': [dict(e) for e in self.db.execute('SELECT rowid AS sequence,state,created_at FROM workflow_events WHERE run_id=? ORDER BY rowid DESC LIMIT 50', (run['id'],))][::-1]}
        return {'sessions': sessions, 'selected': selected, 'messages': messages, 'activity': activity}

    def message(self, p):
        self.keys(p, {'id', 'revision', 'text'})
        row = self.row(p['id'])
        text = safe_message(p['text'])
        intent = interpret_local(text, json.loads(row['intent_json']))
        return self.record(row, p['revision'], text, intent)

    def interpretation_context(self, p):
        self.keys(p, {'id', 'revision', 'text'})
        row = self.row(p['id'])
        text = safe_message(p['text'])
        if type(p['revision']) is not int or p['revision'] != row['revision'] or row['workflow_id'] or row['state'] == 'cancelled':
            raise ValueError('A conversa mudou.')
        return {'text': text, 'previous': json.loads(row['intent_json']), 'revision': row['revision']}

    def interpreted(self, p):
        self.keys(p, {'id', 'revision', 'text', 'intent'})
        self.interpretation_context({k: p[k] for k in ['id', 'revision', 'text']})
        self.keys(p['intent'], {'company_query', 'years'})
        intent = p['intent']
        query, years = intent['company_query'], intent['years']
        if query is not None and (not isinstance(query, str) or len(safe_message(query)) > 200):
            raise ValueError('Empresa interpretada inválida.')
        if not isinstance(years, list) or len(years) > 10:
            raise ValueError('Exercícios interpretados inválidos.')
        if years:
            ReconciliationRequest(source_instance_id='proposal', company_code='proposal', years=tuple(years))
        return self.record(self.row(p['id']), p['revision'], safe_message(p['text']), {
            'company_query': query, 'years': years,
            'message': 'Qual empresa deseja conciliar?' if not query else 'Quais anos deseja conciliar?'})

    def propose(self, query, years):
        # Usado pelo MCP: a proposta continua dependendo da aprovação no desktop.
        self.app.ai_bridge.prepare({'company_query': query, 'years': years})
        row = self.row(self.create({})['id'])
        return self.record(row, 1, 'Proposta recebida por MCP.', {'company_query': query, 'years': years})

    def record(self, row, revision, text, intent):
        if type(revision) is not int or revision != row['revision'] or row['workflow_id'] or row['state'] == 'cancelled':
            raise ValueError('A conversa mudou; atualize antes de enviar o pedido.')
        if self.db.execute('SELECT count(*) FROM ai_messages WHERE session_id=?', (row['id'],)).fetchone()[0] >= 98:
            raise ValueError('Abra uma nova conversa para continuar.')
        proposal = self.app.ai_bridge.prepare({'company_query': intent['company_query'], 'years': intent['years']}) if intent.get('company_query') and intent.get('years') else None
        intent = dict(intent)
        intent['_identities'] = {}
        if proposal and proposal['status'] in {'ready', 'needs_selection'}:
            for candidate in proposal['candidates']:
                if candidate['eligible']:
                    company = self.app.fiscal_company(candidate['source_instance_id'], candidate['company_code'])
                    intent['_identities'][candidate['source_instance_id'] + ':' + candidate['company_code']] = hashlib.sha256(company['tax_id'].encode()).hexdigest()
        if proposal:
            messages = {'ready': 'Confira a empresa e os anos e escolha a autorização da SEFAZ para iniciar.',
                'needs_selection': 'Encontrei mais de uma empresa. Escolha a empresa e a fonte.',
                'needs_refinement': 'Há muitas empresas compatíveis. Informe um nome mais específico.',
                'needs_activity': 'Atualize a confirmação de atividade desta empresa em Integrações.',
                'not_found': 'Não encontrei essa empresa no cadastro disponível. Confira o nome ou atualize Integrações.'}
            reply = messages[proposal['status']]
        else:
            reply = intent.get('message') or 'Informe a empresa e os anos da conciliação.'
        stamp = now()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            changed = self.db.execute('UPDATE ai_sessions SET title=?,intent_json=?,proposal_json=?,state=?,revision=revision+1,updated_at=? WHERE id=? AND revision=? AND workflow_id IS NULL AND state!=?',
                ((intent.get('company_query') or 'Nova conversa')[:80], json.dumps(intent, ensure_ascii=False), json.dumps(proposal, ensure_ascii=False) if proposal else None,
                 'proposal' if proposal else 'clarification', stamp, row['id'], revision, 'cancelled')).rowcount
            if changed != 1:
                raise ValueError('A conversa mudou.')
            self.db.executemany('INSERT INTO ai_messages(session_id,role,text,created_at) VALUES(?,?,?,?)',
                [(row['id'], 'user', text, stamp), (row['id'], 'assistant', reply, stamp)])
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return self.snapshot({'id': row['id']})

    def approve(self, p):
        self.keys(p, {'id', 'revision', 'source_instance_id', 'company_code', 'fiscal_authorized', 'survey_mode'})
        row = self.row(p['id'])
        if type(p['revision']) is not int or type(p['fiscal_authorized']) is not bool or p['survey_mode'] not in {'parallel', 'sequential'}:
            raise ValueError('Confirme o período, o modo e a decisão fiscal.')
        approval = {k: p[k] for k in ['revision', 'source_instance_id', 'company_code', 'fiscal_authorized', 'survey_mode']}
        if row['workflow_id']:
            if json.loads(row['approval_json']) != approval:
                raise ValueError('Esta conversa já foi aprovada com outro escopo.')
            return {'id': row['workflow_id'], 'reused': True}
        if row['revision'] != p['revision'] or row['state'] != 'proposal' or datetime.now(timezone.utc) - datetime.fromisoformat(row['updated_at']) > timedelta(minutes=15):
            raise ValueError('A proposta mudou ou expirou. Envie novamente o pedido.')
        proposal = json.loads(row['proposal_json'])
        if proposal['status'] not in {'ready', 'needs_selection'} or not any(
            c['source_instance_id'] == p['source_instance_id'] and c['company_code'] == p['company_code'] for c in proposal['candidates']):
            raise ValueError('Escolha uma empresa da proposta atual.')
        intent = json.loads(row['intent_json'])
        company = self.app.fiscal_company(p['source_instance_id'], p['company_code'])
        if intent.get('_identities', {}).get(p['source_instance_id'] + ':' + p['company_code']) != hashlib.sha256(company['tax_id'].encode()).hexdigest():
            raise ValueError('A identidade da empresa mudou. Envie novamente o pedido.')
        def link(identifier):
            changed = self.db.execute("UPDATE ai_sessions SET workflow_id=?,approval_json=?,state='approved',revision=revision+1,updated_at=? WHERE id=? AND revision=? AND workflow_id IS NULL AND state='proposal'",
                (identifier, json.dumps(approval, sort_keys=True), now(), row['id'], p['revision'])).rowcount
            if changed != 1:
                raise ValueError('A proposta mudou antes da aprovação.')
        return self.app.workflow.create({'source_instance_id': p['source_instance_id'], 'company_code': p['company_code'],
            'years': intent['years'], 'fiscal_authorized': p['fiscal_authorized'], 'survey_mode': p['survey_mode']}, on_created=link)

    def cancel(self, p):
        self.keys(p, {'id', 'revision'})
        row = self.row(p['id'])
        if type(p['revision']) is not int or row['revision'] != p['revision']:
            raise ValueError('Atualize a conversa antes de cancelar.')
        if row['workflow_id']:
            self.app.workflow.action({'id': row['workflow_id'], 'action': 'cancel'})
        self.db.execute("UPDATE ai_sessions SET state='cancelled',revision=revision+1,updated_at=? WHERE id=? AND revision=?",
            (now(), row['id'], row['revision']))
        return self.snapshot({'id': row['id']})
