const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..'),release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-survey-'));const local=path.join(scratch,'LocalAppData');let app,page;
 try{
  for(const [script,args] of [['seed_repository_e2e.py',[path.join(local,'Pari/Studio/Database')]],['seed_engine_e2e.py',[scratch]],['seed_folder_discovery_e2e.py',[scratch]]]){
   const r=spawnSync('python',[path.join(core,'tests',script),...args],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(r.status,0,r.stderr);
  }
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  async function launch(){app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();await page.getByRole('button',{name:'Conciliações',exact:true}).click();}
  const snapshot=()=>page.evaluate(async()=>{const r=await window.pari.invoke('workflow.snapshot',{});if(!r.ok)throw Error('Snapshot failed');return r.data;});
  const node=async label=>(await snapshot()).nodes.find(n=>n.label===label);
  await launch();await page.getByRole('button',{name:'Nova automação',exact:true}).click();
  const wizard=page.getByRole('dialog');await wizard.getByLabel('Empresa para conciliar').selectOption('42');await wizard.getByLabel('Anos da conciliação').fill('2024,2025');
  await expect(wizard.getByRole('button',{name:'Iniciar automação'})).toBeDisabled();
  await wizard.getByRole('radio',{name:'Não consultar a SEFAZ nesta execução.'}).check();await wizard.getByRole('button',{name:'Iniciar automação'}).click();
  await expect.poll(async()=>(await snapshot()).survey?.version,{timeout:30000}).toBe(2);
  // Synthetic directory reads finish in milliseconds: validate the persisted
  // dispatch and all visible cards rather than requiring a polling race win.
  await expect.poll(async()=>(await snapshot()).events.filter(e=>e.message==='Levantando esta fonte em simultâneo.').length,{timeout:30000}).toBe(5);
  await expect(page.locator('.react-flow__node')).toHaveCount(6);await expect(page.locator('.react-flow__edge')).toHaveCount(5);
  await expect.poll(async()=>(await node('Arquivo de empresas'))?.discovery?.state,{timeout:90000}).toBe('choose');
  await expect.poll(async()=>(await node('Fonte vazia'))?.discovery?.state,{timeout:90000}).toBe('not_found');
  await expect.poll(async()=>(await node('Pasta identificável'))?.state,{timeout:90000}).toBe('succeeded');
  let current=await snapshot();assert.equal(current.survey.mode,'parallel');assert.equal(current.survey.total,5);
  assert.equal(current.nodes.find(n=>n.kind==='inventory').state,'queued');assert.equal(current.nodes.find(n=>n.kind==='accounting').state,'blocked');
  assert.equal(current.survey.phases.length,7);
  const archive=await node('Arquivo de empresas');await page.getByRole('button',{name:/Notificações: 2/}).click();
  const notifications=page.getByRole('region',{name:'Notificações de confirmação'});await expect(notifications.getByRole('button')).toHaveCount(2);await page.screenshot({path:path.join(scratch,'notifications-native.png'),fullPage:false});await notifications.getByRole('button',{name:/Arquivo de empresas/}).click();
  const review=page.getByRole('dialog',{name:'Revisar fonte'});await review.getByRole('checkbox',{name:/Empresa sintética Matriz/}).check();await review.getByRole('button',{name:'Usar pastas selecionadas'}).click();
  await expect.poll(async()=>(await node('Arquivo de empresas'))?.state,{timeout:90000}).toBe('succeeded');await expect(review).toHaveCount(0);
  const empty=await node('Fonte vazia');await page.getByRole('button',{name:/Notificações: 1/}).click();await notifications.getByRole('button',{name:/Fonte vazia/}).click();
  const confirmation=page.getByRole('dialog',{name:'Confirmar informação'});await expect(confirmation).toContainText('Fonte vazia');await expect(confirmation.getByRole('checkbox')).toHaveCount(0);
  await confirmation.getByRole('button',{name:'Confirmar informação',exact:true}).click();
  await expect.poll(async()=>(await snapshot()).survey.percent,{timeout:60000}).toBe(80);
  await expect(page.getByRole('button',{name:/Notificações: 0/})).toBeVisible();
  current=await snapshot();assert.equal(current.survey.complete,false);assert.equal(current.nodes.find(n=>n.kind==='inventory').state,'queued');
  await expect(page.locator('.react-flow__node.is-error')).toHaveCount(1);
  await expect.poll(async()=>(await snapshot()).selected.state,{timeout:60000}).toBe('needs_attention');
  await page.getByLabel('Execução das buscas').selectOption('sequential');
  await expect(page.locator('.react-flow__node')).toHaveCount(6);await expect(page.locator('.react-flow__edge')).toHaveCount(5);
  const sequential=await snapshot();assert.equal(sequential.survey.percent,80);assert.equal(sequential.survey.sources[0].kind,'accounting');
  await app.close();app=null;await launch();await expect(page.locator('.react-flow__node')).toHaveCount(6);await expect(page.locator('.react-flow__edge')).toHaveCount(5);
  const after=await snapshot();assert.equal(after.survey.percent,80);assert.equal(after.survey.mode,'sequential');assert.equal(after.nodes.find(n=>n.kind==='inventory').state,'queued');
  await page.screenshot({path:path.join(scratch,'source-survey-native.png'),fullPage:false});
  console.log(JSON.stringify({status:'PASS',notification_resolution:true,synthetic:true,explicit_fiscal_consent:true,parallel_sources_displayed:true,parallel_dispatch_recorded:true,empty_source_confirmed_and_counted:true,error_does_not_stop_other_sources:true,phase_one_gate_preserved:true,seven_phases:true,mode_switch_preserves_progress:true,restart_persists_decisions:true,scratch}));
 }catch(error){if(page){await page.screenshot({path:path.join(scratch,'failure.png'),fullPage:true}).catch(()=>{});await fs.writeFile(path.join(scratch,'failure.html'),await page.content().catch(()=>''));}console.error('E2E_SCRATCH='+scratch);throw error;}finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
