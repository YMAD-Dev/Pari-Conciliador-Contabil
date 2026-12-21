const fs=require('node:fs/promises');
const path=require('node:path');
const {randomUUID,createHash}=require('node:crypto');
const {readBoundedFile}=require('./fiscal.cjs');

async function importEvidence({engine,directory,dialog,window,scope}) {
  await engine.request('engine.snapshot',scope);
  const selection=await dialog.showOpenDialog(window,{title:'Selecionar evidência da conciliação',properties:['openFile'],filters:[{name:'Documentos contábeis',extensions:['json','csv','ofx','xlsx','xml','pdf','png','jpg','jpeg','tif','tiff']}]});
  if(selection.canceled)return {canceled:true};
  if(selection.filePaths.length!==1)throw Error('Selecione um arquivo.');
  const filename=selection.filePaths[0];
  if(!new Set(['.json','.csv','.ofx','.xlsx','.xml','.pdf','.png','.jpg','.jpeg','.tif','.tiff']).has(path.extname(filename).toLowerCase()))throw Error('Selecione um formato documental suportado.');
  const content=await readBoundedFile(filename,16*1024*1024);
  if(/-----BEGIN (?:[A-Z ]*PRIVATE KEY)|"(?:access_token|refresh_token|client_secret|password)"|^[A-Z_]{0,64}(?:SECRET|PASSWORD|TOKEN|_PASS)[ \t]*=/im.test(content.toString('utf8')))throw Error('O arquivo contém credenciais e não pode ser importado.');
  const id=randomUUID();const folder=path.join(directory,'EngineIncoming');
  await fs.mkdir(folder,{recursive:true});
  await fs.writeFile(path.join(folder,id+'.bin'),content,{flag:'wx',mode:0o600});
  return engine.request('engine.ingest',{...scope,id,name:path.basename(filename),sha256:createHash('sha256').update(content).digest('hex'),size:content.length});
}

async function exportReport({engine,directory,dialog,window,payload}) {
  const result=await engine.request('engine.report.file',payload);
  if(!/^[a-f0-9-]{36}$/.test(result.id)||!Number.isSafeInteger(result.size)||result.size>25*1024*1024)throw Error('Relatório inválido.');
  const content=await readBoundedFile(path.join(directory,'EngineReports',result.id+'.json'),25*1024*1024);
  if(content.length!==result.size||createHash('sha256').update(content).digest('hex')!==result.sha256)throw Error('Integridade do relatório não confirmada.');
  const selection=await dialog.showSaveDialog(window,{title:'Exportar relatório de conferência',defaultPath:'conciliacao-'+payload.id+'.json',filters:[{name:'Relatório auditável JSON',extensions:['json']}]});
  if(selection.canceled)return {canceled:true};
  await engine.request('engine.report.file',payload);
  await fs.writeFile(selection.filePath,content,{flag:'wx'});
  return {exported:true,accounting_approved:false};
}
module.exports={importEvidence,exportReport};
