const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {NiboWorkflow,downloadOrigin,receivedFiles}=require('../desktop/nibo-workflow.cjs');
const TAX='04252011000110';
const scope={id:'flow',revision:1,source_id:'nibo',source_instance_id:'ledger',company_code:'42',tax_id:TAX,request:{years:[2025]}};
const result=value=>({content:[{type:'text',text:JSON.stringify(value)}]});
const TOOLS=['listar_clientes','listar_documentos_recebidos','listar_protocolos','baixar_arquivo_documento_recebido','baixar_arquivo_protocolo','excluir_cliente'];

test('signed file origins reject local hosts, credentials, redirects and unrelated services',()=>{
 for(const url of ['http://test.blob.core.windows.net/a','https://127.0.0.1/a','https://localhost/a','https://test.blob.core.windows.net.evil.org/a','https://user:secret@test.blob.core.windows.net/a','https://example.com/a','https://bucket.s3.amazonaws.com:8443/a'])assert.throws(()=>downloadOrigin(url));
 assert.equal(downloadOrigin('https://test.blob.core.windows.net/file?synthetic=only').hostname,'test.blob.core.windows.net');
 assert.equal(downloadOrigin('https://bucket.s3.amazonaws.com/file').hostname,'bucket.s3.amazonaws.com');
});
test('Nibo workflow uses only exact-company read tools, immediately consumes URL and records provenance',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-nibo-workflow-'));let guards=0;const calls=[],ingested=[];
 const vault={list:async()=>[{instance_id:'nibo',label:'Nibo Contador OAuth',revoked:false}]};
 const client={callTool:async({name,arguments:args})=>{
  calls.push({name,args});
  if(name==='listar_clientes'){assert.equal(args.documento,TAX);return result([{id:'exact-client',documentNumber:TAX}]);}
  if(name==='listar_documentos_recebidos'){assert.equal(args.clienteId,'exact-client');return result([{Files:[{FileId:'file-1',Name:'bank.csv',SizeBytes:100}]}]);}
  if(name==='listar_protocolos')return result([]);
  if(name==='baixar_arquivo_documento_recebido')return result({Url:'https://test.blob.core.windows.net/file?synthetic=only',ValidUntil:new Date(Date.now()+60000).toISOString()});
  throw Error('UNREVIEWED_TOOL_CALLED');
 }};
 const nibo={status:()=>({status:'connected'}),sessions:new Map([['nibo',{tools:TOOLS.map(name=>({name})),client}]])};
 const engine={request:async(op,p)=>{assert.equal(op,'engine.ingest');ingested.push(p);return {id:p.id};}};
 const reader=new NiboWorkflow({nibo,vault,engine,directory,fetchImpl:async(url,init)=>{assert.equal(url.hostname,'test.blob.core.windows.net');assert.equal(init.redirect,'error');assert.equal(init.headers.Authorization,undefined);return new Response('synthetic-bank-file');}});
 const first=await reader.step({},scope,async()=>{guards++;});
 assert.equal(first.checkpoint.documents,1);assert.equal(ingested[0].origin.external_id,'file-1');assert.equal(ingested[0].origin.provider,'nibo-mcp');
 assert.equal(JSON.stringify(first).includes('blob.core'),false);assert.ok(guards>=5);assert.equal(calls.some(c=>c.name==='excluir_cliente'),false);
 const second=await reader.step({checkpoint:first.checkpoint},scope,async()=>{});
 assert.equal(second.checkpoint.phase,'protocols');assert.equal(ingested.length,1);
});
test('ambiguous client or ended credential cannot download any file',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-nibo-workflow-'));
 let active=true;const vault={list:async()=>active?[{instance_id:'nibo',label:'Nibo Contador OAuth'}]:[]};
 const client={callTool:async({name})=>{assert.equal(name,'listar_clientes');return result([{id:'other-client',documentNumber:'11111111000191'}]);}};
 const nibo={status:()=>({status:'connected'}),sessions:new Map([['nibo',{tools:TOOLS.map(name=>({name})),client}]])};
 const reader=new NiboWorkflow({nibo,vault,engine:{},directory,fetchImpl:()=>{throw Error('MUST_NOT_FETCH');}});
 await assert.rejects(reader.step({},scope,async()=>{}),/COMPANY_AMBIGUOUS/);active=false;
 await assert.rejects(reader.step({},scope,async()=>{}),/AUTH_REQUIRED/);
});
test('received document metadata is bounded and protocol files retain their protocol id',()=>{
 assert.deepEqual(receivedFiles([{Id:12,FileId:'file-2',FileName:'guide.pdf'}],true),[{id:'file-2',name:'guide.pdf',protocolId:12,size:null}]);
 assert.throws(()=>receivedFiles([{FileId:'file-2',Name:'guide.pdf'}],true));
});
