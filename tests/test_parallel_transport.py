import json,queue,unittest
from concurrent.futures import ThreadPoolExecutor
from pari_core.studio_bridge import StdioAuthorizedJsonTransport
from pari_sdk.contracts import ConnectorError


class Pipe:
    def __init__(self,invalid=False):self.incoming=queue.Queue();self.requests=[];self.invalid=invalid
    def write(self,data):
        self.requests.append(json.loads(data))
        if self.invalid:self.incoming.put(b'{"type":"host_response","request_id":999,"ok":true,"data":{}}\n')
        elif len(self.requests)==3:
            for message in reversed(self.requests):
                self.incoming.put(json.dumps({'type':'host_response','request_id':message['request_id'],'ok':True,'data':message['payload']}).encode()+b'\n')
    def flush(self):pass
    def readline(self,_):return self.incoming.get(timeout=5)


class ParallelTransportTests(unittest.TestCase):
    def test_out_of_order_responses_are_delivered_to_the_right_callers(self):
        pipe=Pipe();transport=StdioAuthorizedJsonTransport(stdin=pipe,stdout=pipe,concurrent=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures=[pool.submit(transport.workflow_call,{'source':i}) for i in range(3)]
            self.assertEqual([future.result(timeout=8) for future in futures],[{'source':0},{'source':1},{'source':2}])
        self.assertEqual(len({r['request_id'] for r in pipe.requests}),3)
    def test_unexpected_response_fails_the_channel_closed(self):
        pipe=Pipe(invalid=True);transport=StdioAuthorizedJsonTransport(stdin=pipe,stdout=pipe,concurrent=True)
        with self.assertRaises(ConnectorError):transport.workflow_call({'source':1})
        with self.assertRaises(ConnectorError):transport.workflow_call({'source':2})
