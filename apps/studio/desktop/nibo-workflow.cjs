const fs=require('node:fs/promises'),path=require('node:path');
const {randomUUID,createHash}=require('node:crypto');
const READ_TOOLS=new Set(['listar_clientes','listar_documentos_recebidos','listar_protocolos','baixar_arquivo_documento_recebido','baixar_arquivo_protocolo']);
const SUFFIXES=new Set(['.pdf','.xml','.csv','.ofx','.xlsx','.xls','.docx','.ods','.png','.jpg','.jpeg','.tif','.tiff','.txt']);
const MAX=16*1024*1024;

function downloadOrigin(value){
 const url=new URL(value);const h=url.hostname;
 if(url.protocol!=='https:'||url.port||url.username||url.password||url.hash||url.href.length>8192||!(/(^|\.)nibo\.com\.br$/.test(h)||/^[a-z0-9-]+\.blob\.core\.windows\.net$/.test(h)||/(^|\.)s3([.-][a-z0-9-]+)?\.amazonaws\.com$/.test(h)))throw Error('WORKFLOW_NIBO_DOWNLOAD_ORIGIN');
 return url;
}
function unpack(result){
 if(result?.isError||JSON.stringify(result).length>2*1024*1024)throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');
 if(Array.isArray(result.structuredContent))return result.structuredContent;
 const parts=result.content?.filter(c=>c.type==='text')||[];
 if(parts.length!==1)throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');
 try{return JSON.parse(parts[0].text);}catch{throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');}
}
function receivedFiles(data,protocols){
 const output=[],seen=new Set(),pending=[{value:data,depth:0}];let visited=0;
 while(pending.length){
  const {value,depth}=pending.pop();if(depth>16||++visited>20000)throw Error('WORKFLOW_NIBO_RESPONSE_LIMIT');
  if(!value||typeof value!=='object')continue;
  if(typeof value.FileId==='string'){
   const name=value.FileName||value.Name||value.name;
   if(value.FileId.length>512||/[\x00-\x1f]/.test(value.FileId)||typeof name!=='string'||name.length>200)throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');
   const protocolId=protocols?value.Id:undefined;
   if(protocols&&!Number.isSafeInteger(protocolId))throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');
   if(!seen.has(value.FileId)){seen.add(value.FileId);output.push({id:value.FileId,name:path.win32.basename(name),protocolId,size:value.FileSizeBytes??value.SizeBytes??value.Size??null});}
  }
  for(const child of Object.values(value))if(child&&typeof child==='object')pending.push({value:child,depth:depth+1});
 }
 return output;
}

class NiboWorkflow {
 constructor({nibo,vault,engine,directory,fetchImpl=fetch}){Object.assign(this,{nibo,vault,engine,directory,fetchImpl});this.cache=new Map();}
 async active(id){return (await this.vault.list()).some(c=>c.instance_id===id&&c.label==='Nibo Contador OAuth'&&!c.revoked);}
 async step(payload,scope,guard){
  const id=scope.source_id;let cp=payload.checkpoint||{};
  const allowed=new Set(['month_index','phase','file_offset','protocol_skip','documents','pages','skipped','client_id','listing_hash','error_code']);
  if(!cp||typeof cp!=='object'||Array.isArray(cp)||Object.keys(cp).some(k=>!allowed.has(k)))throw Error('WORKFLOW_NIBO_CHECKPOINT_INVALID');
  for(const k of ['month_index','file_offset','protocol_skip','documents','pages','skipped'])if(cp[k]!==undefined&&(!Number.isSafeInteger(cp[k])||cp[k]<0||cp[k]>10000))throw Error('WORKFLOW_NIBO_CHECKPOINT_INVALID');
  if(!await this.active(id))throw Error('WORKFLOW_NIBO_AUTH_REQUIRED');
  if(this.nibo.status(id).status!=='connected'){
   await this.nibo.start(id,{interactive:false});const session=this.nibo.sessions.get(id);await session?.task;
   if(this.nibo.status(id).status!=='connected')throw Error('WORKFLOW_NIBO_AUTH_REQUIRED');
  }
  const session=this.nibo.sessions.get(id);
  const call=async(name,args)=>{if(!READ_TOOLS.has(name)||!session.tools.some(t=>t.name===name))throw Error('WORKFLOW_NIBO_TOOL_REQUIRED');await guard();if(!await this.active(id))throw Error('WORKFLOW_NIBO_AUTH_REQUIRED');return unpack(await session.client.callTool({name,arguments:args}));};
  const clients=await call('listar_clientes',{documento:scope.tax_id,situacao:'todos',quantidade:2,pular:0});
  if(!Array.isArray(clients)||clients.length!==1||typeof clients[0].id!=='string'||String(clients[0].documentNumber||'').replace(/\D/g,'')!==scope.tax_id)throw Error('WORKFLOW_NIBO_COMPANY_AMBIGUOUS');
  const client=clients[0].id;if(cp.client_id&&cp.client_id!==client)throw Error('WORKFLOW_NIBO_COMPANY_AMBIGUOUS');
  const index=cp.month_index||0;const years=scope.request.years;if(index>=years.length*12)throw Error('WORKFLOW_NIBO_CHECKPOINT_INVALID');
  const year=years[Math.floor(index/12)],month=index%12+1,phase=cp.phase||'documents';
  if(!['documents','protocols'].includes(phase))throw Error('WORKFLOW_NIBO_CHECKPOINT_INVALID');
  const skip=cp.protocol_skip||0;
  const key=JSON.stringify([id,scope.id,scope.revision,client,year,month,phase,skip]);let cached=this.cache.get(key);
  if(!cached||cached.until<Date.now()){
   let raw;
   if(phase==='documents')raw=await call('listar_documentos_recebidos',{clienteId:client,ano:year,mes:month});
   else{
    const end=new Date(Date.UTC(year,month,0)).toISOString().slice(0,10);
    raw=await call('listar_protocolos',{clienteId:client,dataVencimentoInicio:`${year}-${String(month).padStart(2,'0')}-01`,dataVencimentoFim:end,pular:skip,quantidade:100,situacao:'todas',situacaoCliente:'todos'});
   }
   if(!Array.isArray(raw))throw Error('WORKFLOW_NIBO_RESPONSE_INVALID');
   cached={until:Date.now()+300000,files:receivedFiles(raw,phase==='protocols'),more:phase==='protocols'&&raw.length===100};
   if(this.cache.size>100)this.cache.delete(this.cache.keys().next().value);
   this.cache.set(key,cached);
  }
  const listingHash=createHash('sha256').update(JSON.stringify(cached.files)).digest('hex');
  if(cp.listing_hash&&cp.listing_hash!==listingHash)cp={...cp,file_offset:0};
  cp={...cp,listing_hash:listingHash,client_id:client,month_index:index,phase,documents:cp.documents||0,pages:cp.pages||0};delete cp.error_code;
  const offset=cp.file_offset||0;const file=cached.files[offset];
  if(cp.documents>=1000)throw Error('WORKFLOW_DOCUMENT_LIMIT');
  if(file){
   if(!SUFFIXES.has(path.extname(file.name).toLowerCase())||typeof file.size==='number'&&file.size>MAX){cp.skipped=(cp.skipped||0)+1;}
   else{
    const meta=await call(phase==='documents'?'baixar_arquivo_documento_recebido':'baixar_arquivo_protocolo',phase==='documents'?{arquivoId:file.id}:{arquivoId:file.id,protocoloId:file.protocolId});
    const link=meta.Url||meta.url;const validity=meta.ValidUntil||meta.validUntil;
    if(typeof link!=='string'||typeof validity!=='string'||Date.parse(validity)<=Date.now()||!Number.isFinite(Date.parse(validity)))throw Error('WORKFLOW_NIBO_LINK_INVALID');
    const url=downloadOrigin(link);await guard();
    const response=await this.fetchImpl(url,{redirect:'error',signal:AbortSignal.timeout(30000),headers:{Accept:'application/octet-stream'}});
    if(!response.ok||!response.body)throw Error('WORKFLOW_NIBO_DOWNLOAD_FAILED');
    const chunks=[];let size=0;const reader=response.body.getReader();
    try{for(;;){const r=await reader.read();if(r.done)break;size+=r.value.byteLength;if(size>MAX){await reader.cancel();throw Error('WORKFLOW_DOCUMENT_LIMIT');}chunks.push(Buffer.from(r.value));}}finally{reader.releaseLock();}
    const bytes=Buffer.concat(chunks);if(!bytes.length)throw Error('WORKFLOW_NIBO_DOWNLOAD_FAILED');
    if(/-----BEGIN (?:[A-Z ]*PRIVATE KEY)|"(?:access_token|refresh_token|client_secret|password)"/i.test(bytes.toString('utf8')))throw Error('WORKFLOW_DOCUMENT_CREDENTIAL_BLOCKED');
    await guard();if(!await this.active(id))throw Error('WORKFLOW_NIBO_AUTH_REQUIRED');
    const input=randomUUID(),folder=path.join(this.directory,'EngineIncoming');await fs.mkdir(folder,{recursive:true});await fs.writeFile(path.join(folder,input+'.bin'),bytes,{flag:'wx',mode:0o600});
    await this.engine.request('engine.ingest',{source_instance_id:scope.source_instance_id,company_code:scope.company_code,id:input,name:file.name,sha256:createHash('sha256').update(bytes).digest('hex'),size:bytes.length,
      origin:{provider:'nibo-mcp',source_id:id,external_id:file.id,locator:`${year}-${String(month).padStart(2,'0')}/${phase}`}});
    cp.documents++;
   }
   cp.file_offset=offset+1;
  }else{
   cp.pages++;cp.file_offset=0;delete cp.listing_hash;this.cache.delete(key);
   if(phase==='documents')cp.phase='protocols';
   else if(cached.more)cp.protocol_skip=skip+100;
   else{cp.month_index=index+1;cp.phase='documents';cp.protocol_skip=0;}
  }
  return {state:cp.month_index>=years.length*12?(cp.skipped?'needs_attention':'succeeded'):'queued',code:'WORKFLOW_NIBO_READ',checkpoint:cp};
 }
}
module.exports={NiboWorkflow,downloadOrigin,receivedFiles,unpack,READ_TOOLS};
