"""RPC local por stdio: sem porta TCP, shell ou carregamento de plugin externo."""
import argparse
import json
from pathlib import Path
import sys
from threading import Lock

from .local_app import AppError, LocalApplication
from pari_sdk.adapters.nibo import NIBO_CREDENTIAL_HEADER, NIBO_ORIGIN, NIBO_SCHEDULES_PATH
from pari_sdk.contracts import ConnectorError

MAX_MESSAGE = 256 * 1024


class StdioAuthorizedJsonTransport:
    """Broker one fixed-origin request through the Electron main process."""

    def __init__(self, *, stdin=None, stdout=None, concurrent=False):
        self.sequence = 0
        self.lock = Lock()
        self.stdin = stdin if stdin is not None else sys.stdin.buffer
        self.stdout = stdout if stdout is not None else sys.stdout.buffer
        self.channel=None
        if concurrent:
            from .parallel_transport import ParallelHostChannel
            self.channel=ParallelHostChannel(self.stdin,self.stdout,MAX_MESSAGE)

    def repository_call(self,payload):
        return self._private_call('microsoft365.repository',payload)

    def fiscal_call(self,payload):
        return self._private_call('fiscal.collect',payload)

    def workflow_call(self,payload):
        return self._private_call('workflow.host',payload)

    def _private_call(self, operation, payload):
        if self.channel:return self.channel.call(operation,payload)
        with self.lock:
            self.sequence+=1
            request_id=self.sequence
            encoded=json.dumps({'type':'host_request','request_id':request_id,'operation':operation,'payload':payload},ensure_ascii=False).encode('utf-8')
            if len(encoded)>64*1024:raise ConnectorError(code='HOST_REQUEST_TOO_LARGE')
            self.stdout.write(encoded+b'\n');self.stdout.flush()
            raw=self.stdin.readline(MAX_MESSAGE+1)
            if len(raw)>MAX_MESSAGE or not raw.endswith(b'\n'):raise ConnectorError(code='HOST_RESPONSE_INVALID')
            try:response=json.loads(raw)
            except (ValueError,UnicodeDecodeError):raise ConnectorError(code='HOST_RESPONSE_INVALID') from None
            if (not isinstance(response,dict) or response.get('type')!='host_response' or response.get('request_id')!=request_id
                or type(response.get('ok')) is not bool):raise ConnectorError(code='HOST_RESPONSE_INVALID')
            if not response['ok']:
                code=response.get('error','HOST_REQUEST_FAILED')
                if not isinstance(code,str) or not code.isascii() or not code.replace('_','').isalnum() or len(code)>64:code='HOST_REQUEST_FAILED'
                raise ConnectorError(code=code)
            if not isinstance(response.get('data'),dict):raise ConnectorError(code='HOST_RESPONSE_INVALID')
            return response['data']

    def get_json(self, context, *, credential, credential_header, origin, path, query,
                 timeout_seconds, max_response_bytes):
        if origin != NIBO_ORIGIN or path != NIBO_SCHEDULES_PATH or credential_header != NIBO_CREDENTIAL_HEADER:
            raise ConnectorError(code="UNSUPPORTED_HOST_REQUEST")
        if not isinstance(query, dict) or set(query) - {"$orderby", "$skip", "$top"}:
            raise ConnectorError(code="INVALID_QUERY")
        if self.channel:
            return self.channel.call('nibo.schedules.get',{'instanceId':context.instance_id,'credentialId':credential.id,'query':query,'timeoutSeconds':timeout_seconds,'maxResponseBytes':max_response_bytes})
        with self.lock:
            self.sequence += 1
            request_id = self.sequence
            payload = {
                "instanceId": context.instance_id,
                "credentialId": credential.id,
                "query": query,
                "timeoutSeconds": timeout_seconds,
                "maxResponseBytes": max_response_bytes,
            }
            request = {"type": "host_request", "request_id": request_id,
                       "operation": "nibo.schedules.get", "payload": payload}
            encoded = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > 64 * 1024:
                raise ConnectorError(code="HOST_REQUEST_TOO_LARGE")
            self.stdout.write(encoded + b"\n")
            self.stdout.flush()
            line = self.stdin.readline(MAX_MESSAGE + 1)
            if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                raise ConnectorError(code="HOST_RESPONSE_INVALID")
            try:
                response = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ConnectorError(code="HOST_RESPONSE_INVALID") from None
            if (not isinstance(response, dict) or response.get("type") != "host_response"
                    or response.get("request_id") != request_id or type(response.get("ok")) is not bool):
                raise ConnectorError(code="HOST_RESPONSE_INVALID")
            if not response["ok"]:
                error = response.get("error")
                code = error if isinstance(error, str) and error.isascii() and error.replace("_", "").isalnum() else "HOST_REQUEST_FAILED"
                raise ConnectorError(code=code)
            data = response.get("data")
            if not isinstance(data, dict):
                raise ConnectorError(code="INVALID_UPSTREAM_RESPONSE")
            return data


def main():
    if '--fiscal-secret-request' in sys.argv:
        from .fiscal_secrets import main as secret_main
        secret_main()
        return
    parser = argparse.ArgumentParser(description="Processo local do Pari Studio")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument('--repository-job',help='Executar uma única preparação já registrada na fila local.')
    parser.add_argument('--output-job',action='store_true',help='A tarefa indicada pertence à fila de saída.')
    parser.add_argument('--index-job',action='store_true',help='A tarefa indicada atualiza o índice de metadados.')
    parser.add_argument('--fiscal-job',help='Executar uma consulta fiscal já autorizada e registrada.')
    parser.add_argument('--engine-job',help='Executar uma conciliação sobre evidências disponíveis.')
    parser.add_argument('--workflow-job',help='Executar uma unidade retomável da automação.')
    parser.add_argument('--fiscal-reprocess',action='store_true',help='Reprocessar apenas a resposta privada já vinculada à tarefa.')
    parser.add_argument('--mcp', action='store_true', help='Servidor MCP local de propostas e acompanhamento.')
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    application = LocalApplication(args.data_dir, host_transport=StdioAuthorizedJsonTransport(concurrent=bool(args.workflow_job)))
    try:
        if args.mcp:
            from .mcp_server import serve
            serve(application)
            return
        if args.workflow_job:
            try:
                from .worker_limits import bound_accounting_worker
                bound_accounting_worker()
                result=application.dispatch('workflow.tick',{'id':args.workflow_job})
                print(json.dumps({'ok':True,'data':result},ensure_ascii=False))
            except Exception:
                print(json.dumps({'ok':False,'error':'Consulte a etapa da automação.'},ensure_ascii=False))
            return
        if args.engine_job:
            limited=False
            try:
                from .worker_limits import bound_accounting_worker
                bound_accounting_worker()
                limited=True
                result=application.dispatch('engine.run',{'id':args.engine_job})
                print(json.dumps({'ok':True,'data':result},ensure_ascii=False))
            except Exception:
                if not limited:
                    application.db.execute("UPDATE engine_runs SET state='blocked',error_code='ENGINE_WORKER_ISOLATION_REQUIRED' WHERE id=? AND state='queued'",(args.engine_job,))
                print(json.dumps({'ok':False,'error':'Consulte o estado da conciliação.'},ensure_ascii=False))
            return
        if args.fiscal_job:
            try:
                result=application.dispatch('fiscal.reprocess' if args.fiscal_reprocess else 'fiscal.run',{'id':args.fiscal_job})
                print(json.dumps({'ok':True,'data':result},ensure_ascii=False))
            except Exception:
                print(json.dumps({'ok':False,'error':'Consulte o estado da fila fiscal.'},ensure_ascii=False))
            return
        if args.repository_job:
            try:
                result=application.dispatch('repository.index.run' if args.index_job else 'repository.output.run' if args.output_job else 'repository.job.run',{'id':args.repository_job})
                print(json.dumps({'ok':True,'data':result},ensure_ascii=False))
            except Exception:
                print(json.dumps({'ok':False,'error':'Não foi possível executar a preparação. Consulte a fila local.'},ensure_ascii=False))
            return
        while True:
            line = sys.stdin.buffer.readline(MAX_MESSAGE + 1)
            if not line:
                break
            identifier = None
            try:
                if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                    # Encerra o protocolo desalin­hado; não interpreta fragmentos como novas chamadas.
                    break
                request = json.loads(line)
                if not isinstance(request, dict) or set(request) != {"id", "operation", "payload"}:
                    raise AppError("Solicitação local inválida.")
                identifier = request["id"]
                if type(identifier) is not int or identifier < 1 or not isinstance(request["operation"], str):
                    raise AppError("Identificador de solicitação inválido.")
                result = application.dispatch(request["operation"], request["payload"])
                response = {"id": identifier, "ok": True, "data": result}
            except AppError as exc:
                response = {"id": identifier, "ok": False, "error": str(exc)}
            except Exception:
                response = {"id": identifier, "ok": False, "error": "Não foi possível concluir a operação local. Confira os dados e tente novamente."}
            print(json.dumps(response, ensure_ascii=False))
    finally:
        application.close()


if __name__ == "__main__":
    main()
