"""Multiplexação limitada do broker privado, somente no worker de automação."""
import json
from concurrent.futures import Future,TimeoutError
from threading import Lock,Thread
from pari_sdk.contracts import ConnectorError


class ParallelHostChannel:
    def __init__(self,stdin,stdout,limit):
        self.stdin=stdin;self.stdout=stdout;self.limit=limit;self.lock=Lock()
        self.pending={};self.sequence=0;self.reader=None;self.failed=False

    def call(self,operation,payload):
        with self.lock:
            if self.failed or len(self.pending)>=40:raise ConnectorError(code='HOST_CHANNEL_UNAVAILABLE')
            self.sequence+=1;identifier=self.sequence
            encoded=json.dumps({'type':'host_request','request_id':identifier,'operation':operation,'payload':payload},ensure_ascii=False).encode()
            if len(encoded)>64*1024:raise ConnectorError(code='HOST_REQUEST_TOO_LARGE')
            future=Future();self.pending[identifier]=future
            if self.reader is None:
                self.reader=Thread(target=self._read,daemon=True);self.reader.start()
            try:self.stdout.write(encoded+b'\n');self.stdout.flush()
            except Exception:
                self.pending.pop(identifier,None);raise ConnectorError(code='HOST_CHANNEL_UNAVAILABLE') from None
        try:return future.result(timeout=85)
        except TimeoutError:
            self._fail();raise ConnectorError(code='HOST_RESPONSE_TIMEOUT') from None

    def _fail(self):
        with self.lock:
            self.failed=True;pending=list(self.pending.values());self.pending.clear()
        for future in pending:
            if not future.done():future.set_exception(ConnectorError(code='HOST_RESPONSE_INVALID'))

    def _read(self):
        try:
            while True:
                raw=self.stdin.readline(self.limit+1)
                if len(raw)>self.limit or not raw.endswith(b'\n'):raise ValueError()
                response=json.loads(raw)
                if not isinstance(response,dict) or response.get('type')!='host_response' or type(response.get('request_id')) is not int or type(response.get('ok')) is not bool:raise ValueError()
                with self.lock:future=self.pending.pop(response['request_id'],None)
                if future is None:raise ValueError()
                if response['ok']:
                    if not isinstance(response.get('data'),dict):
                        future.set_exception(ConnectorError(code='HOST_RESPONSE_INVALID'));raise ValueError()
                    future.set_result(response['data'])
                else:
                    code=response.get('error','HOST_REQUEST_FAILED')
                    if not isinstance(code,str) or not code.isascii() or not code.replace('_','').isalnum() or len(code)>64:code='HOST_REQUEST_FAILED'
                    future.set_exception(ConnectorError(code=code))
                with self.lock:
                    if not self.pending:
                        self.reader=None
                        return
        except Exception:self._fail()
