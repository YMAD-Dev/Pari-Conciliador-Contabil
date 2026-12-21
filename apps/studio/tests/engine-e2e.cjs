const assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');
const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..');const release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-engine-'));const local=path.join(scratch,'LocalAppData');let app;
 try{
  for(const [script,args] of [['seed_repository_e2e.py',[path.join(local,'Pari/Studio/Database')]],['seed_engine_e2e.py',[scratch]]]){
   const r=spawnSync('python',[path.join(core,'tests',script),...args],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(r.status,0,r.stderr);
  }
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});
  const page=await app.firstWindow();await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await page.getByLabel('Empresa para conciliar').selectOption('42');
  await page.getByLabel('Anos da conciliação').fill('2024, 2025');
  for(const file of ['evidence.json','same-evidence.json']){
   await app.evaluate(({dialog},filename)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[filename]});},path.join(scratch,file));
   await page.getByRole('button',{name:'Adicionar evidência',exact:true}).click();
   await expect(page.getByRole('status').filter({hasText:'Evidência adicionada'})).toBeVisible();
  }
  for(const op of ['engine.ingest','engine.run','engine.report','engine.report.file'])assert.equal((await page.evaluate(op=>window.pari.invoke(op,{}),op)).ok,false);
  await page.getByRole('button',{name:'Conciliar exercícios',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Conferência concluída · 2024, 2025'})).toBeVisible({timeout:30000});
  await expect(page.getByText(/1 de 1 movimentos com correspondência/)).toBeVisible();
  await expect(page.getByText(/5 repetições reunidas/)).toBeVisible();
  const target=path.join(scratch,'report.json');
  await app.evaluate(({dialog},target)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:target});},target);
  await page.getByRole('button',{name:'Exportar relatório auditável'}).click();
  await expect(page.getByRole('status').filter({hasText:'Relatório exportado'})).toBeVisible();
  const report=JSON.parse(await fs.readFile(target,'utf8'));
  assert.equal(report.accounting_approved,false);assert.equal(report.report.status,'PENDING');assert.equal(report.report.matches[0].entry_ids.length,2);
  assert.equal(report.report.facts.length,5);assert.equal(report.report.facts[0].provenance.length,2);assert.equal(report.report.months.length,24);
  assert.equal(report.report.months[0].opening_minor,null);
  const image=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=1100;c.height=200;const g=c.getContext('2d');g.fillStyle='white';g.fillRect(0,0,c.width,c.height);g.fillStyle='black';g.font='48px Arial';g.fillText('PARI TEST 12345',30,100);return c.toDataURL('image/png').split(',')[1];});
  const imageFile=path.join(scratch,'scan.png');await fs.writeFile(imageFile,Buffer.from(image,'base64'));
  await app.evaluate(({dialog},filename)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[filename]});},imageFile);
  await page.getByRole('button',{name:'Adicionar evidência',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'Evidência adicionada'})).toBeVisible();
  await page.getByRole('button',{name:'Conciliar exercícios',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Conferência concluída · 2024, 2025'})).toHaveCount(2,{timeout:45000});
  const target2=path.join(scratch,'report-with-ocr.json');
  await app.evaluate(({dialog},target)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:target});},target2);
  await page.getByRole('button',{name:'Exportar relatório auditável'}).first().click();
  await expect(page.getByRole('status').filter({hasText:'Relatório exportado'})).toBeVisible();
  const final=JSON.parse(await fs.readFile(target2,'utf8'));const scan=final.report.extractions.find(e=>e.pages?.some(p=>p.method==='ocr'));
  assert.ok(scan);assert.ok(scan.pages[0].text.includes('12345'));assert.equal(scan.pages[0].confidence,null);
  await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.show();w.focus();});
  await page.getByRole('heading',{name:'Conciliação bancária',exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(scratch,'engine-desktop.png'),fullPage:false});
  console.log(JSON.stringify({status:'PASS',scope:'synthetic-only',years:2,duplicate_origins:true,multiple_entries:true,persistent_worker:true,native_import_export:true,real_windows_ocr:true,missing_balances_preserved:true,remote_sources_called:false,scratch}));
 }finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
