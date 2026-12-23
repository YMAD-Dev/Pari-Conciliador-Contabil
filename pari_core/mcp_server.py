"""MCP stdio local: propostas e acompanhamento; aprovação exclusiva do desktop."""
import json
import sys


PROTOCOL = '2025-11-25'
TOOLS = [
    {'name': 'pari_propose_reconciliation', 'description': 'Preparar conciliação para revisão no Pari. Não executa nem autoriza a SEFAZ.',
     'inputSchema': {'type': 'object', 'additionalProperties': False,
        'properties': {'company_query': {'type': 'string', 'minLength': 1, 'maxLength': 200},
            'years': {'type': 'array', 'minItems': 1, 'maxItems': 10, 'items': {'type': 'integer'}}},
        'required': ['company_query', 'years']}},
    {'name': 'pari_session_status', 'description': 'Acompanhar somente uma sessão criada por esta conexão MCP.',
     'inputSchema': {'type': 'object', 'additionalProperties': False, 'properties': {'id': {'type': 'string'}}, 'required': ['id']},
     'annotations': {'readOnlyHint': True}},
    {'name': 'pari_cancel_session', 'description': 'Cancelar a proposta ou execução vinculada a uma sessão desta conexão.',
     'inputSchema': {'type': 'object', 'additionalProperties': False,
        'properties': {'id': {'type': 'string'}, 'revision': {'type': 'integer'}}, 'required': ['id', 'revision']}},
]


class McpServer:
    def __init__(self, app):
        self.app = app
        self.sessions = set()
        self.initialized = False
        self.negotiated = False

    def handle(self, message):
        identifier = message.get('id') if isinstance(message, dict) else None
        def error(code, text):
            return {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': code, 'message': text}}
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
            return error(-32600, 'Invalid request')
        if 'id' in message and (type(identifier) not in {int, str} or isinstance(identifier, str) and len(identifier) > 100):
            return error(-32600, 'Invalid id')
        method, params = message['method'], message.get('params', {})
        if not isinstance(params, dict):
            return error(-32602, 'Invalid params')
        if method == 'notifications/initialized' and 'id' not in message:
            self.initialized = self.negotiated
            return None
        if 'id' not in message:
            return None
        if method == 'initialize':
            if self.negotiated or not isinstance(params.get('protocolVersion'), str) or not isinstance(params.get('capabilities'), dict) or not isinstance(params.get('clientInfo'), dict):
                return error(-32602, 'Invalid initialization')
            self.negotiated = True
            version = params['protocolVersion'] if params['protocolVersion'] in {PROTOCOL, '2025-06-18', '2025-03-26', '2024-11-05'} else PROTOCOL
            result = {'protocolVersion': version, 'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'pari', 'version': '0.1.0'},
                'instructions': 'Propostas exigem aprovação no Pari. Nunca envie credenciais ou tente executar comandos.'}
        elif method == 'ping':
            result = {}
        elif not self.initialized:
            return error(-32000, 'Initialize first')
        elif method == 'tools/list':
            if set(params) - {'_meta'}:
                return error(-32602, 'Invalid params')
            result = {'tools': TOOLS}
        elif method == 'tools/call':
            name, args = params.get('name'), params.get('arguments', {})
            if name not in {t['name'] for t in TOOLS}:
                return error(-32602, 'Unknown tool')
            try:
                if set(params) - {'name', 'arguments', '_meta'} or not isinstance(args, dict):
                    raise ValueError('Invalid params')
                if name == 'pari_propose_reconciliation':
                    self.app.assistant.keys(args, {'company_query', 'years'})
                    if len(self.sessions) >= 100:
                        raise ValueError('Session limit')
                    data = self.app.assistant.propose(args['company_query'], args['years'])
                    self.sessions.add(data['selected']['id'])
                else:
                    self.app.assistant.keys(args, {'id'} if name == 'pari_session_status' else {'id', 'revision'})
                    if not isinstance(args['id'], str) or args['id'] not in self.sessions:
                        raise ValueError('Session not owned')
                    data = self.app.assistant.snapshot(args) if name == 'pari_session_status' else self.app.assistant.cancel(args)
                # A lista global de sessões do desktop não pertence à conexão MCP.
                data.pop('sessions', None)
                result = {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}], 'isError': False}
            except Exception:
                result = {'content': [{'type': 'text', 'text': 'Confira a sessão, a empresa e os exercícios no Pari.'}], 'isError': True}
        else:
            return error(-32601, 'Method not found')
        return {'jsonrpc': '2.0', 'id': identifier, 'result': result}


def serve(app):
    server = McpServer(app)
    while True:
        line = sys.stdin.readline(262145)
        if not line:
            return
        if len(line.encode('utf-8')) > 262144 or not line.endswith('\n'):
            return
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            try:
                response = server.handle(message)
            except Exception:
                response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
