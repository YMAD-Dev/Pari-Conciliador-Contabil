const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {FiscalHost}=require('../desktop/fiscal.cjs');

async function fixture(t) {
  const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-fiscal-host-'));t.after(()=>fs.rm(directory,{recursive:true,force:true}));
  const entries=[];
  const vault={list:async()=>entries,store:async value=>{const e={...value,id:'ref-'+entries.length,revoked:false};entries.push(e);return {id:e.id};},
    revoke:async id=>{entries.find(e=>e.id===id).revoked=true;},withCredential:async(id,instance,callback)=>{
      const e=entries.find(e=>e.id===id&&e.instance_id===instance&&!e.revoked);if(!e)throw Error('REVOKED');return callback(e.value);
    }};
  const host=new FiscalHost({directory,vault});
  host.workerCall=async r=>r.operation==='health'?{worker_version:'1.0.0'}:r.operation==='inspect'?{
    tax_id:r.tax_id,valid_from:new Date(Date.now()-10000).toISOString(),valid_until:new Date(Date.now()+3600000).toISOString(),fingerprint:'a'.repeat(64)}:{status:'137',last_nsu:'0'.repeat(15),max_nsu:'0'.repeat(15),documents:[]};
  const company={source_instance_id:'source',company_code:'42',tax_id:'04252011000110'};
  const payload={source_instance_id:'source',company_code:'42',uf:'GO',password:'synthetic-known-password',use_workbook:false,workbook_password:'',sheet:'',identity_column:'CNPJ',password_column:'SENHA'};
  const pfx=path.join(directory,'input.pfx');await fs.writeFile(pfx,'synthetic fixture bytes; worker mocked');
  return {host,company,payload,pfx,entries,directory};
}

test('certificate binding persists only password reference; rebind and revoke terminate access',async t=>{
  const f=await fixture(t);const first=await f.host.bind(f.company,f.payload,f.pfx);
  assert.equal((await f.host.status()).bindings[0].available,true);
  const config=await fs.readFile(f.host.file,'utf8');assert.equal(config.includes(f.payload.password),false);
  const second=await f.host.bind(f.company,f.payload,f.pfx);
  assert.notEqual(first.id,second.id);assert.equal(f.entries[0].revoked,true);
  assert.equal((await f.host.status()).bindings.filter(b=>b.available).length,1);
  await f.host.revoke(second.id);assert.equal((await f.host.status()).bindings.some(b=>b.available),false);
  await assert.rejects(()=>f.host.collect({...f.company,nsu:'0'.repeat(15)}),/CERTIFICATE_BINDING_REQUIRED/);
});

test('native collection enforces exact company and certificate hash before use',async t=>{
  const f=await fixture(t);const binding=await f.host.bind(f.company,f.payload,f.pfx);
  await assert.rejects(()=>f.host.collect({...f.company,company_code:'43',nsu:'0'.repeat(15)}),/CERTIFICATE_BINDING_REQUIRED/);
  const result=await f.host.collect({...f.company,nsu:'0'.repeat(15)});
  assert.deepEqual(Object.keys(result).sort(),['id','sha256','size']);
  await fs.writeFile(path.join(f.directory,'FiscalCertificates',binding.id+'.pfx'),'modified');
  await assert.rejects(()=>f.host.collect({...f.company,nsu:'0'.repeat(15)}),/CERTIFICATE_SOURCE_CHANGED/);
});

test('certificate inspection failure never stores a credential',async t=>{
  const f=await fixture(t);f.host.workerCall=async()=>{throw Error('CERTIFICATE_COMPANY_MISMATCH');};
  await assert.rejects(()=>f.host.bind(f.company,f.payload,f.pfx),/CERTIFICATE_COMPANY_MISMATCH/);assert.equal(f.entries.length,0);
});

test('missing worker is reported as unavailable without false support claim',async t=>{
  const f=await fixture(t);f.host.workerCall=async()=>{throw Error('FISCAL_RUNTIME_REQUIRED');};
  assert.equal((await f.host.status()).runtime_available,false);
});

test('revocation during an in-flight request discards its response',async t=>{
  const f=await fixture(t);const binding=await f.host.bind(f.company,f.payload,f.pfx);
  f.host.workerCall=async()=>{await f.host.revoke(binding.id);return {status:'137',documents:[]};};
  await assert.rejects(()=>f.host.collect({...f.company,nsu:'0'.repeat(15)}),/CERTIFICATE_BINDING_REVOKED/);
  await assert.rejects(()=>fs.access(path.join(f.directory,'FiscalIncoming')));
});

test('file source must be bounded and have a single link',async t=>{
  const {readBoundedFile}=require('../desktop/fiscal.cjs');const f=await fixture(t);
  await assert.rejects(()=>readBoundedFile(f.pfx,1),/FISCAL_FILE_INVALID/);
  const link=path.join(f.directory,'hardlink.pfx');await fs.link(f.pfx,link);
  await assert.rejects(()=>readBoundedFile(f.pfx,1024),/FISCAL_FILE_INVALID/);
});
