const assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');
const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..');const release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-workflow-'));const local=path.join(scratch,'LocalAppData');let app,page;
 try{
  for(const [script,args] of [['seed_repository_e2e.py',[path.join(local,'Pari/Studio/Database')]],['seed_engine_e2e.py',[scratch]],['seed_workflow_e2e.py',[scratch]]]){
   const r=spawnSync('python',[path.join(core,'tests',script),...args],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(r.status,0,r.stderr);
  }
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  async function launch(){app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();await page.getByRole('button',{name:'Concilia\u00e7\u00f5es',exact:true}).click();}
  async function state(){return page.evaluate(async()=>{const r=await window.pari.invoke('workflow.snapshot',{});if(!r.ok)throw Error('Snapshot unavailable');return r.data;});}
  await launch();
  await page.getByRole('button',{name:'Nova automa\u00e7\u00e3o',exact:true}).click();
  await page.getByLabel('Empresa para conciliar').selectOption('42');
  await page.getByLabel('Anos da concilia\u00e7\u00e3o').fill('2024, 2025');
  await page.getByRole('button',{name:'Iniciar automa\u00e7\u00e3o',exact:true}).click();
  await expect.poll(async()=>(await state()).selected?.id).toBeTruthy();
  const runId=(await state()).selected.id;
  await page.getByRole('button',{name:'Pausar',exact:true}).click();
  await expect.poll(async()=>(await state()).selected.state).toBe('paused');
  const scopeNode=(await state()).nodes[0];
  await page.evaluate(async({id,node})=>window.pari.invoke('workflow.layout',{id,positions:[{id:node,x:77,y:144}]}),{id:runId,node:scopeNode.id});
  await app.close();app=null;await launch();
  const restored=await state();assert.equal(restored.selected.id,runId);assert.equal(restored.selected.state,'paused');assert.equal(restored.nodes[0].x,77);
  await page.getByRole('button',{name:'Retomar',exact:true}).click();
  await expect.poll(async()=>(await state()).selected.state,{timeout:90000}).toBe('needs_attention');
  const collected=await state();
  const repository=collected.nodes.find(n=>n.kind==='repository');assert.equal(repository.state,'succeeded');assert.equal(repository.progress.documents,2);assert.equal(repository.progress.pages,2);
  assert.equal(collected.nodes.find(n=>n.kind==='accounting').state,'blocked');
  assert.equal(collected.nodes.find(n=>n.kind==='fiscal').state,'skipped');
  for(const op of ['engine.ingest','engine.run','engine.report','engine.report.file','workflow.tick','workflow.ready','workflow.authorize-host','source.accounting.read'])assert.equal((await page.evaluate(op=>window.pari.invoke(op,{}),op)).ok,false);
  await page.getByRole('button',{name:'Lista',exact:true}).click();
  await page.getByRole('button',{name:/Relat\u00f3rio e evid\u00eancias/}).click();
  const inspector=page.getByRole('complementary',{name:/Detalhes:/});
  async function exportReport(target){
   await app.evaluate(({dialog},target)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:target});},target);
   await inspector.getByRole('button',{name:'Exportar relat\u00f3rio audit\u00e1vel'}).click();
   await expect.poll(async()=>fs.readFile(target,'utf8').then(JSON.parse).catch(()=>null)).toBeTruthy();
   return JSON.parse(await fs.readFile(target,'utf8'));
  }
  const report=await exportReport(path.join(scratch,'report.json'));
  assert.equal(report.accounting_approved,false);assert.equal(report.report.status,'PENDING');assert.equal(report.report.matches[0].entry_ids.length,2);
  assert.equal(report.report.facts.length,5);assert.equal(report.report.extractions[0].origins.length,2);assert.equal(report.report.months.length,24);assert.equal(report.report.months[0].opening_minor,null);
  const image=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=1100;c.height=200;const g=c.getContext('2d');g.fillStyle='white';g.fillRect(0,0,c.width,c.height);g.fillStyle='black';g.font='48px Arial';g.fillText('PARI TEST 12345',30,100);return c.toDataURL('image/png').split(',')[1];});
  const imageFile=path.join(scratch,'scan.png');await fs.writeFile(imageFile,Buffer.from(image,'base64'));
  await app.evaluate(({dialog},filename)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[filename]});},imageFile);
  const oldEngine=collected.nodes.find(n=>n.kind==='engine').progress.engine_id;
  await inspector.getByRole('button',{name:'Adicionar evid\u00eancia',exact:true}).click();
  await expect.poll(async()=>{const v=await state();return v.selected.state==='needs_attention'&&v.nodes.find(n=>n.kind==='engine').progress.engine_id!==oldEngine;},{timeout:90000}).toBe(true);
  const final=await exportReport(path.join(scratch,'report-with-ocr.json'));const scan=final.report.extractions.find(e=>e.pages?.some(p=>p.method==='ocr'));
  assert.ok(scan);assert.ok(scan.pages[0].text.includes('12345'));assert.equal(scan.pages[0].confidence,null);
  await page.getByRole('button',{name:'Fechar detalhes'}).click();await page.getByRole('button',{name:'Fluxo',exact:true}).click();
  await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.show();w.focus();});
  await page.screenshot({path:path.join(scratch,'workflow-desktop.png'),fullPage:false});
  console.log(JSON.stringify({status:'PASS',scope:'synthetic-only',years:2,recursive_collection:true,duplicate_origins:true,multiple_entries:true,pause_restart_resume:true,layout_persistent:true,source_gaps_do_not_stop_other_sources:true,native_import_export:true,real_windows_ocr:true,automatic_invalidation:true,missing_balances_preserved:true,remote_sources_called:false,scratch}));
 }finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
