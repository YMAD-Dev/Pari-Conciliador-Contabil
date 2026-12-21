const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID, createHash } = require('node:crypto');
const { spawn } = require('node:child_process');

const UFS = new Set('AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split(' '));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
async function readBoundedFile(file,maximum) {
  const before=await fs.lstat(file);
  if(!before.isFile()||before.isSymbolicLink()||before.nlink!==1||before.size>maximum)throw new Error('FISCAL_FILE_INVALID');
  const handle=await fs.open(file,'r');
  try {
    const opened=await handle.stat();
    if(!opened.isFile()||opened.nlink!==1||opened.size>maximum||opened.dev!==before.dev||opened.ino!==before.ino||opened.mtimeMs!==before.mtimeMs||opened.size!==before.size)throw new Error('FISCAL_FILE_CHANGED');
    const content=Buffer.alloc(opened.size+1);let read=0;
    while(read<content.length){const result=await handle.read(content,read,content.length-read,read);if(!result.bytesRead)break;read+=result.bytesRead;}
    const after=await handle.stat();
    if(read!==opened.size||after.size!==opened.size||after.mtimeMs!==opened.mtimeMs)throw new Error('FISCAL_FILE_CHANGED');
    return content.subarray(0,read);
  } finally {await handle.close();}
}
function keys(payload, expected) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload) || Object.keys(payload).sort().join('|') !== [...expected].sort().join('|')) throw new Error('FISCAL_REQUEST_INVALID');
}

/** Canal sem shell ou logs brutos. O resultado secreto pertence só ao main. */
async function privateProcess(executable, args, cwd, request, maximum = 12 * 1024 * 1024) {
  const env = {};
  for (const key of ['SystemRoot','WINDIR','TEMP','TMP','LOCALAPPDATA','USERPROFILE','PATH','PATHEXT']) if (process.env[key]) env[key] = process.env[key];
  env.PYTHONUTF8='1';env.PYTHONIOENCODING='utf-8';
  return new Promise((resolve, reject) => {
    const child = spawn(executable,args,{cwd,env,shell:false,windowsHide:true,stdio:['pipe','pipe','pipe']});
    let output=[], size=0, settled=false;
    const finish = (error, value) => { if(settled)return;settled=true;clearTimeout(timer);error?reject(error):resolve(value); };
    const timer=setTimeout(()=>{child.kill();finish(new Error('FISCAL_WORKER_TIMEOUT'));},70000);
    child.stderr.on('data',()=>{});
    child.stdout.on('data',chunk=>{size+=chunk.length;if(size>maximum){child.kill();finish(new Error('FISCAL_RESPONSE_TOO_LARGE'));}else output.push(chunk);});
    child.on('error',()=>finish(new Error('FISCAL_RUNTIME_REQUIRED')));
    child.stdin.on('error',()=>finish(new Error('FISCAL_WORKER_FAILED')));
    child.on('close',code=>{
      if(code!==0)return finish(new Error('FISCAL_WORKER_FAILED'));
      try { const result=JSON.parse(Buffer.concat(output).toString('utf8'));
        if(result.protocol!==1 || typeof result.ok!=='boolean')throw new Error();
        if(!result.ok)return finish(new Error(/^(FISCAL|CERTIFICATE|PASSWORD|WORKBOOK)_[A-Z_]{2,64}$/.test(result.error)?result.error:'FISCAL_WORKER_FAILED'));
        finish(null,result);
      }catch { finish(new Error('FISCAL_WORKER_FAILED')); }
    });
    child.stdin.end(JSON.stringify(request)+'\n');
  });
}

class FiscalHost {
  constructor({directory,vault,php,worker,secretExecutable,secretArgs,secretCwd}) {
    Object.assign(this,{directory,vault,php,worker,secretExecutable,secretArgs,secretCwd});
    this.file=path.join(directory,'fiscal-certificates.json');
    this.busy=new Set();
  }
  async read() {
    try { const stat=await fs.lstat(this.file);if(!stat.isFile()||stat.isSymbolicLink()||stat.size>256*1024)throw new Error();
      const data=JSON.parse(await fs.readFile(this.file,'utf8'));if(data.version!==1||!Array.isArray(data.bindings)||data.bindings.length>200)throw new Error();return data;
    } catch(error) { if(error.code==='ENOENT')return {version:1,bindings:[]};throw new Error('FISCAL_CONFIG_INVALID'); }
  }
  async write(data) {
    await fs.mkdir(this.directory,{recursive:true});
    const temporary=this.file+'.'+randomUUID()+'.tmp';
    await fs.writeFile(temporary,JSON.stringify(data),{flag:'wx',mode:0o600});await fs.rename(temporary,this.file);
  }
  async workerCall(request) {
    return (await privateProcess(this.php,[this.worker],path.dirname(this.php),{protocol:1,...request})).data;
  }
  async status() {
    let runtime;
    try {runtime=await this.workerCall({operation:'health'});}catch{return {runtime_available:false,bindings:[],message:'O worker fiscal não está instalado. Use um pacote do Pari com o módulo fiscal.'};}
    const data=await this.read();const references=await this.vault.list();
    return {runtime_available:true,runtime,bindings:data.bindings.map(({id,source_instance_id,company_code,tax_id,uf,valid_from,valid_until,fingerprint,password_ref,revoked})=>({id,source_instance_id,company_code,tax_id,uf,valid_from,valid_until,fingerprint,
      available:!revoked && Date.parse(valid_from)<=Date.now() && Date.parse(valid_until)>Date.now() && references.some(r=>r.id===password_ref&&!r.revoked&&r.purpose==='fiscal-certificate-password'&&r.instance_id===id)}))};
  }
  async bind(company,payload,pfxPath,workbookPath=null) {
    keys(payload,['source_instance_id','company_code','uf','password','use_workbook','workbook_password','sheet','identity_column','password_column']);
    if(!UFS.has(payload.uf)||typeof payload.password!=='string'||payload.password.length>1024||typeof payload.use_workbook!=='boolean')throw new Error('FISCAL_REQUEST_INVALID');
    let password=payload.password;
    if(payload.use_workbook) {
      for(const field of ['workbook_password','sheet','identity_column','password_column'])if(typeof payload[field]!=='string'||payload[field].length>1024)throw new Error('FISCAL_REQUEST_INVALID');
      const workbook=await readBoundedFile(workbookPath,16*1024*1024);
      const result=await privateProcess(this.secretExecutable,[...this.secretArgs,'--fiscal-secret-request'],this.secretCwd,{protocol:1,operation:'spreadsheet-password',content:workbook.toString('base64'),tax_id:company.tax_id,
        workbook_password:payload.workbook_password||null,sheet:payload.sheet||null,identity_column:payload.identity_column,password_column:payload.password_column},65536);
      password=result.password;
    }
    const bytes=await readBoundedFile(pfxPath,1024*1024);
    const metadata=await this.workerCall({operation:'inspect',pfx:bytes.toString('base64'),password,tax_id:company.tax_id});
    if(metadata.tax_id!==company.tax_id || !Number.isFinite(Date.parse(metadata.valid_until)) || !/^[a-f0-9]{64}$/.test(metadata.fingerprint))throw new Error('CERTIFICATE_COMPANY_MISMATCH');
    const data=await this.read();const id=randomUUID();
    const saved=await this.vault.store({label:'Senha do certificado A1',value:password,instance_id:id,purpose:'fiscal-certificate-password'});
    let persisted=false;
    try {
      await fs.mkdir(path.join(this.directory,'FiscalCertificates'),{recursive:true});
      await fs.writeFile(path.join(this.directory,'FiscalCertificates',id+'.pfx'),bytes,{flag:'wx',mode:0o600});
      data.bindings.push({id,source_instance_id:company.source_instance_id,company_code:company.company_code,...metadata,uf:payload.uf,
        password_ref:saved.id,pfx_sha256:digest(bytes),created_at:new Date().toISOString(),revoked:false});
      if(data.bindings.length>200)throw new Error('FISCAL_CONFIG_LIMIT');
      const old=data.bindings.filter(b=>b.id!==id&&b.source_instance_id===company.source_instance_id&&b.company_code===company.company_code&&!b.revoked);
      for(const binding of old)binding.revoked=true;
      await this.write(data);
      persisted=true;
      for(const binding of old)await this.vault.revoke(binding.password_ref);
      return {id,...metadata,uf:payload.uf};
    } catch(error) { if(!persisted)await this.vault.revoke(saved.id);throw error; }
  }
  async revoke(id) {
    const data=await this.read();const binding=data.bindings.find(b=>b.id===id&&!b.revoked);
    if(!binding)throw new Error('CERTIFICATE_BINDING_REQUIRED');
    binding.revoked=true;await this.write(data);await this.vault.revoke(binding.password_ref);
    return {revoked:true};
  }
  async collect(payload) {
    keys(payload,['source_instance_id','company_code','tax_id','nsu']);
    if(!/^\d{14}$/.test(payload.tax_id)||!/^\d{15}$/.test(payload.nsu))throw new Error('FISCAL_REQUEST_INVALID');
    if(this.busy.has(payload.tax_id))throw new Error('FISCAL_JOB_ALREADY_RUNNING');
    this.busy.add(payload.tax_id);
    try {
      const data=await this.read();const matches=data.bindings.filter(b=>!b.revoked&&b.source_instance_id===payload.source_instance_id&&b.company_code===payload.company_code&&b.tax_id===payload.tax_id);
      if(matches.length!==1)throw new Error('CERTIFICATE_BINDING_REQUIRED');
      const binding=matches[0];
      const file=path.join(this.directory,'FiscalCertificates',binding.id+'.pfx');
      const pfx=await readBoundedFile(file,1024*1024);if(digest(pfx)!==binding.pfx_sha256)throw new Error('CERTIFICATE_SOURCE_CHANGED');
      const references=await this.vault.list();if(!references.some(r=>r.id===binding.password_ref&&r.instance_id===binding.id&&!r.revoked&&r.purpose==='fiscal-certificate-password'))throw new Error('CERTIFICATE_BINDING_REQUIRED');
      const result=await this.vault.withCredential(binding.password_ref,binding.id,password=>this.workerCall({operation:'distribute',tax_id:payload.tax_id,nsu:payload.nsu,uf:binding.uf,pfx:pfx.toString('base64'),password}));
      const latest=await this.read();const latestReferences=await this.vault.list();
      if(!latest.bindings.some(b=>b.id===binding.id&&!b.revoked)||!latestReferences.some(r=>r.id===binding.password_ref&&!r.revoked&&r.instance_id===binding.id))throw new Error('CERTIFICATE_BINDING_REVOKED');
      const id=randomUUID();const content=Buffer.from(JSON.stringify(result));
      await fs.mkdir(path.join(this.directory,'FiscalIncoming'),{recursive:true});
      await fs.writeFile(path.join(this.directory,'FiscalIncoming',id+'.json'),content,{flag:'wx',mode:0o600});
      return {id,sha256:digest(content),size:content.length};
    } finally {this.busy.delete(payload.tax_id);}
  }
}
module.exports={FiscalHost,privateProcess,readBoundedFile};
