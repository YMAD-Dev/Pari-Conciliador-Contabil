const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {randomUUID}=require('node:crypto');
const {Microsoft365Repositories,hash}=require('../desktop/microsoft365-repositories.cjs');

const connection={id:'10000000-0000-4000-8000-000000000001',client_id:'20000000-0000-4000-8000-000000000002',tenant_id:'organizations',
  label:'Cloud sintética',provider:'onedrive',access_mode:'both',enabled:true,drive_id:'drive-test',root_item_id:'root',account_id:'fixture-account'};

function fakeVault(){const entries=[];return {entries,list:async()=>entries.map(({value,...metadata})=>metadata),
 revoke:async id=>{entries.find(e=>e.id===id).revoked=true;},
 store:async entry=>{const id=randomUUID();entries.push({...entry,id,revoked:false});return{id};},
 withCredential:async(id,instance,action)=>{const entry=entries.find(e=>e.id===id && e.instance_id===instance && !e.revoked);assert.ok(entry);return action(entry.value);},
 replaceCache:async(id,instance,value,purpose)=>{const entry=entries.find(e=>e.id===id && e.instance_id===instance && e.purpose===purpose && !e.revoked);assert.ok(entry);entry.value=value;}};}

function graphFixture(){
 const items=new Map([['root',{id:'root',name:'Autorizada',folder:{},parentReference:{driveId:'drive-test'}}],
 ['source',{id:'source',name:'report.txt',file:{},size:9,eTag:'source-v1',content:Buffer.from('synthetic'),parentReference:{id:'root',driveId:'drive-test'}}],
 ['outside',{id:'outside',name:'Private.txt',file:{},size:7,eTag:'other',content:Buffer.from('outside'),parentReference:{id:'foreign',driveId:'other-drive'}}]]);
 const sessions=new Map(),requests=[];let counter=0,failNextChunk=false,failed=false;
 const metadata=item=>{const {content,...result}=item;return result;};
 const children=parent=>[...items.values()].filter(i=>i.parentReference?.id===parent);
 const child=(parent,name)=>children(parent).find(i=>i.name===name);
 const json=(value,status=200)=>Response.json(value,{status});
 const fetchImpl=async(input,init={})=>{
  const url=new URL(input);const method=init.method || 'GET';requests.push({origin:url.origin,path:url.pathname,authorization:init.headers?.Authorization,method,range:init.headers?.['Content-Range']});
  if(url.hostname==='download.fixture.1drv.com'){
   assert.equal(init.headers?.Authorization,undefined);assert.equal(init.credentials,'omit');return new Response(items.get(url.pathname.slice(1)).content);
  }
  if(url.hostname==='upload.fixture.1drv.com'){
   assert.equal(init.headers?.Authorization,undefined);const session=sessions.get(url.pathname.slice(1));
   if(!session)return json({},404);
   if(method==='GET')return json({nextExpectedRanges:[session.bytes.length+'-']});
   if(method==='PUT'){
    if(failNextChunk && session.bytes.length>0 && !failed){failed=true;throw Error('synthetic interruption');}
    const range=init.headers['Content-Range'].match(/^bytes (\d+)-(\d+)\/(\d+)$/);assert.ok(range);assert.equal(Number(range[1]),session.bytes.length);
    session.bytes=Buffer.concat([session.bytes,Buffer.from(init.body)]);
    if(session.bytes.length===Number(range[3])){
     if(child(session.parent,session.name))return json({},409);
     const item={id:'file-'+(++counter),name:session.name,file:{},size:session.bytes.length,eTag:'version-'+counter,content:session.bytes,parentReference:{id:session.parent,driveId:'drive-test'}};
     items.set(item.id,item);return json(metadata(item),201);
    }
    return json({nextExpectedRanges:[session.bytes.length+'-']},202);
   }
  }
  assert.equal(url.origin,'https://graph.microsoft.com');assert.equal(init.headers.Authorization,'Bearer fixture-native-token');
  if(url.pathname==='/v1.0/me/drive')return json({id:'drive-test',name:'Fixture Drive'});
  if(url.pathname==='/v1.0/sites/tenant.sharepoint.com:/')return json({id:'site-test'});
  if(url.pathname==='/v1.0/sites/site-test/drives')return json({value:[{id:'drive-test',name:'Documents'}]});
  if(url.pathname==='/v1.0/drives/drive-test/root')return json(metadata(items.get('root')));
  const match=url.pathname.match(/^\/v1\.0\/drives\/drive-test\/items\/([^/:]+)(.*)$/);
  assert.ok(match,'unexpected Graph path');let item=items.get(decodeURIComponent(match[1]));if(!item)return json({},404);
  const suffix=match[2];
  if(suffix==='/delta')return json({value:[...children(item.id).map(metadata),{id:'deleted-file',deleted:{}}],
    '@odata.deltaLink':'https://graph.microsoft.com/v1.0/drives/drive-test/items/root/delta?token=fixture'});
  if(!suffix)return json(metadata(item));
  if(suffix==='/children'){
   if(method==='GET')return json({value:children(item.id).map(metadata)});
   const body=JSON.parse(init.body);assert.equal(body['@microsoft.graph.conflictBehavior'],'fail');
   if(child(item.id,body.name))return json({},409);
   const folder={id:'folder-'+(++counter),name:body.name,folder:{},parentReference:{id:item.id,driveId:'drive-test'}};items.set(folder.id,folder);return json(metadata(folder),201);
  }
  if(suffix==='/content')return new Response(null,{status:302,headers:{location:'https://download.fixture.1drv.com/'+item.id+'?preauthorized=synthetic'}});
  if(suffix.startsWith(':/')){
   let relative=suffix.slice(2);let operation='lookup';
   if(relative.endsWith(':/createUploadSession')){operation='session';relative=relative.slice(0,-21);}
   else if(relative.endsWith(':/content')){operation='empty';relative=relative.slice(0,-9);}
   const parts=relative.split('/').map(decodeURIComponent);
   for(const name of parts.slice(0,-1)){item=child(item.id,name);if(!item)return json({},404);}
   const name=parts.at(-1);
   if(operation==='session'){
    const requestBody=JSON.parse(init.body);assert.equal(requestBody.item['@microsoft.graph.conflictBehavior'],'fail');
    if(Object.hasOwn(requestBody.item,'name'))return json({error:{code:'invalidRequest'}},400);
    if(child(item.id,name))return json({},409);
    const sessionId='session-'+(++counter);sessions.set(sessionId,{parent:item.id,name,bytes:Buffer.alloc(0)});
    return json({uploadUrl:'https://upload.fixture.1drv.com/'+sessionId,expirationDateTime:new Date(Date.now()+3600000).toISOString()});
   }
   if(operation==='empty'){
    assert.equal(url.searchParams.get('@microsoft.graph.conflictBehavior'),'fail');if(child(item.id,name))return json({},409);
    const empty={id:'file-'+(++counter),name,file:{},size:0,eTag:'empty-'+counter,content:Buffer.alloc(0),parentReference:{id:item.id,driveId:'drive-test'}};
    items.set(empty.id,empty);return json(metadata(empty),201);
   }
   const found=child(item.id,name);return found?json(metadata(found)):json({},404);
  }
  throw Error('unexpected synthetic request');
 };
 return {items,requests,fetchImpl,interrupt:()=>{failNextChunk=true;}};
}

async function fixture(t){
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-cloud-contract-'));
 t.after(async()=>{const relative=path.relative(os.tmpdir(),directory);assert.ok(relative && !relative.startsWith('..') && !path.isAbsolute(relative));await fs.rm(directory,{recursive:true,force:true});});
 await fs.writeFile(path.join(directory,'microsoft365-repositories.json'),JSON.stringify({version:1,connections:[connection]}));
 const graph=graphFixture(),vault=fakeVault();
 const auth={withToken:async(config,action)=>{assert.equal(config.id,connection.id);return action('fixture-native-token','fixture-account');},status:async()=>({status:'connected'}),close:()=>{}};
 const host=new Microsoft365Repositories({directory,vault,auth,fetchImpl:graph.fetchImpl});
 return {directory,graph,vault,host};
}

test('Graph lists bounded metadata and downloads without forwarding bearer to preauthenticated host',async t=>{
 const {host,graph,directory}=await fixture(t);
 const page=await host.repository({id:connection.id,verb:'browse',folder_id:'',cursor:null});
 assert.equal(page.resources.length,1);assert.equal(page.resources[0].name,'report.txt');assert.equal(page.source_content_read,false);
 const result=await host.repository({id:connection.id,verb:'download',resource_id:'source',source_version:hash('source-v1')});
 assert.equal((await fs.readFile(path.join(directory,'CloudIncoming',result.file_id+'.blob'))).toString(),'synthetic');
 assert.equal(result.sha256,hash('synthetic'));
 assert.ok(graph.requests.some(r=>r.origin==='https://download.fixture.1drv.com' && !r.authorization));
});

test('Graph rejects resources outside selected root, stale source and hostile cursors',async t=>{
 const {host,graph}=await fixture(t);
 await assert.rejects(host.repository({id:connection.id,verb:'download',resource_id:'outside',source_version:hash('other')}),/CLOUD_SCOPE_REJECTED/);
 await assert.rejects(host.repository({id:connection.id,verb:'download',resource_id:'source',source_version:hash('stale')}),/REPOSITORY_SOURCE_CHANGED/);
 await assert.rejects(host.repository({id:connection.id,verb:'browse',folder_id:'',cursor:'https://untrusted.invalid/next'}),/CLOUD_CURSOR_REJECTED/);
 assert.equal(graph.requests.some(r=>r.origin==='https://untrusted.invalid'),false);
 assert.equal(graph.requests.some(r=>r.path.includes('outside/content')),false);
});

async function payload(directory,files){
 const packageReference=randomUUID(),root=path.join(directory,'OutputPackages',packageReference);await fs.mkdir(root,{recursive:true});
 const inventory=[];for(const [name,bytes] of Object.entries(files)){const target=path.join(root,...name.split('/'));await fs.mkdir(path.dirname(target),{recursive:true});await fs.writeFile(target,bytes);inventory.push({path:name,bytes:bytes.length,sha256:hash(bytes)});}
 return {id:connection.id,verb:'deliver',package_reference:packageReference,idempotency_key:hash(packageReference),inventory,expected_version:null};
}

test('remote output verifies every file, is idempotent and detects destination tampering',async t=>{
 const {host,graph,directory}=await fixture(t);
 const task=await payload(directory,{'manifest.json':Buffer.from('{"synthetic":true}'),'reports/report.txt':Buffer.from('approved synthetic'),'empty.txt':Buffer.alloc(0)});
 const result=await host.repository(task);assert.equal(result.receipt.verified,true);
 assert.equal((await host.repository(task)).receipt.sha256,result.receipt.sha256);
 assert.equal((await host.repository({id:connection.id,verb:'verify',receipt:result.receipt})).verified,true);
 const changed=[...graph.items.values()].find(i=>i.name==='report.txt' && i.id!=='source');changed.content=Buffer.from('altered synthetic');changed.size=changed.content.length;changed.eTag='changed';
 assert.equal((await host.repository({id:connection.id,verb:'verify',receipt:result.receipt})).verified,false);
 await assert.rejects(host.repository(task),/OUTPUT_DESTINATION_CONFLICT/);
});

test('interrupted upload resumes from encrypted session state without overwriting',async t=>{
 const {host,graph,directory,vault}=await fixture(t);
 const task=await payload(directory,{'large.txt':Buffer.alloc(4*1024*1024,65)});graph.interrupt();
 await assert.rejects(host.repository(task),/synthetic interruption/);
 assert.ok(vault.entries.some(e=>e.purpose==='microsoft365-transfer' && e.value.includes('upload.fixture')));
 const configText=await fs.readFile(path.join(directory,'microsoft365-repositories.json'),'utf8');assert.equal(configText.includes('upload.fixture'),false);
 const result=await host.repository(task);assert.equal(result.receipt.verified,true);
 assert.ok(graph.requests.some(r=>r.range?.startsWith('bytes 3276800-')));
});

test('delta stays within the configured folder and rejects foreign cursor locations',async t=>{
 const {host,graph}=await fixture(t);
 const result=await host.repository({id:connection.id,verb:'delta',cursor:null});
 assert.equal(result.supported,true);assert.equal(result.resources.length,1);assert.deepEqual(result.deleted_ids,['deleted-file']);assert.equal(result.source_content_read,false);
 const next=await host.repository({id:connection.id,verb:'delta',cursor:result.delta_cursor});assert.equal(next.resources[0].resource_id,'source');
 await assert.rejects(host.repository({id:connection.id,verb:'delta',cursor:'https://untrusted.invalid/delta?token=fixture'}),/CLOUD_CURSOR_REJECTED/);
 assert.equal(graph.requests.some(r=>r.origin==='https://untrusted.invalid'),false);
});

test('SharePoint accepts a granted root site and discovers its document libraries',async t=>{
 const {host,directory}=await fixture(t);
 await fs.writeFile(path.join(directory,'microsoft365-repositories.json'),JSON.stringify({version:1,connections:[{...connection,provider:'sharepoint',site_url:'https://tenant.sharepoint.com/'}]}));
 const result=await host.roots(connection.id);assert.equal(result.folders.length,1);assert.equal(result.folders[0].drive_id,'drive-test');
});
