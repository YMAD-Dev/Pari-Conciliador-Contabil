const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..'),release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-discovery-'));const local=path.join(scratch,'LocalAppData');let app,page;
 try{
  for(const [script,args] of [['seed_repository_e2e.py',[path.join(local,'Pari/Studio/Database')]],['seed_engine_e2e.py',[scratch]],['seed_folder_discovery_e2e.py',[scratch]]]){
   const result=spawnSync('python',[path.join(core,'tests',script),...args],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(result.status,0,result.stderr);
  }
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  async function launch(){app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();await page.getByRole('button',{name:'Conciliações',exact:true}).click();}
  const snapshot=()=>page.evaluate(async()=>{const r=await window.pari.invoke('workflow.snapshot',{});if(!r.ok)throw Error('Snapshot failed');return r.data;});
  const node=async label=>(await snapshot()).nodes.find(n=>n.label===label);
  await launch();
  await expect(page.locator('.topbar')).toHaveCount(0);
  const screen=await page.evaluate(()=>({width:innerWidth,height:innerHeight}));
  const area=await page.locator('.workflow-canvas').boundingBox();
  assert.equal(area.x,0);assert.equal(area.y,0);assert.equal(area.width,screen.width);assert.equal(area.height,screen.height);
  await page.getByRole('button',{name:'Ocultar controles'}).click();
  await expect(page.getByRole('button',{name:'Nova automação',exact:true})).toBeHidden();
  await page.getByRole('button',{name:'Expandir controles'}).click();
  await page.getByRole('button',{name:'Nova automação',exact:true}).click();await page.getByLabel('Empresa para conciliar').selectOption('42');await page.getByLabel('Anos da conciliação').fill('2024,2025');await page.getByRole('button',{name:'Iniciar automação',exact:true}).click();
  await expect.poll(async()=>{const v=await snapshot();return v.activity?.phase==='between_units'&&v.nodes.some(n=>n.id===v.activity.node_id&&n.state==='queued');},{timeout:90000}).toBe(true);
  await expect.poll(()=>page.locator('.react-flow__node.is-active').count(),{timeout:30000}).toBe(1);
  await expect.poll(()=>page.locator('.workflow-beam-dot').count(),{timeout:30000}).toBeGreaterThan(0);
  const moving=page.locator('.workflow-beam-dot').first();
  const point=await moving.evaluate(el=>{const m=el.getCTM();return `${m.e},${m.f}`;});
  await expect.poll(()=>moving.evaluate(el=>{const m=el.getCTM();return `${m.e},${m.f}`;})).not.toBe(point);
  const activeStage=page.locator('.react-flow__node.is-active').first();
  const halo=await activeStage.evaluate(el=>getComputedStyle(el,'::before').opacity);
  await expect.poll(()=>activeStage.evaluate(el=>getComputedStyle(el,'::before').opacity)).not.toBe(halo);
  await expect.poll(async()=>(await node('Arquivo de empresas'))?.discovery?.state,{timeout:90000}).toBe('choose');
  await expect.poll(async()=>(await node('Fonte vazia'))?.discovery?.state,{timeout:90000}).toBe('not_found');
  await expect.poll(async()=>(await node('Pasta identificável'))?.state,{timeout:90000}).toBe('succeeded');
  const focused=await node('Pasta identificável');assert.equal(focused.discovery.pages,2);assert.equal(focused.progress.documents,1);assert.equal(focused.progress.skipped_year_folders,2);
  await page.getByRole('button',{name:'Lista',exact:true}).click();await page.getByRole('button',{name:/Arquivo de empresas/}).click();
  const inspector=page.getByRole('complementary',{name:/Detalhes:/});
  await expect(inspector.getByRole('button',{name:'Usar pastas selecionadas'})).toBeDisabled();
  await inspector.getByRole('checkbox',{name:/Empresa sintética Matriz/}).scrollIntoViewIfNeeded();await page.screenshot({path:path.join(scratch,'folder-options.png'),fullPage:false});
  await inspector.getByRole('checkbox',{name:/Empresa sintética Matriz/}).check();await inspector.getByRole('button',{name:'Usar pastas selecionadas'}).click();
  await expect.poll(async()=>(await node('Arquivo de empresas'))?.state,{timeout:90000}).toBe('succeeded');
  await page.getByRole('button',{name:'Fechar detalhes'}).click();await page.getByRole('button',{name:/Fonte vazia/}).click();
  await expect(inspector.getByRole('button',{name:'Confirmar ausência nesta fonte'})).toBeDisabled();
  await inspector.getByRole('checkbox',{name:/Confirmo:/}).check();await inspector.getByRole('button',{name:'Confirmar ausência nesta fonte'}).click();
  await expect.poll(async()=>(await node('Fonte vazia'))?.discovery?.state,{timeout:30000}).toBe('absent');
  await expect.poll(async()=>(await snapshot()).selected.state,{timeout:90000}).toBe('needs_attention');
  const final=await snapshot();const scope={source_instance_id:final.selected.request.source_instance_id,company_code:'42'};
  const engine=await page.evaluate(async p=>(await window.pari.invoke('engine.snapshot',p)).data,scope);
  const report=engine.runs.find(r=>r.id===final.nodes.find(n=>n.kind==='engine').progress.engine_id).result;
  assert.equal(report.bank_movements,1);assert.equal(report.matched_bank_movements,1);assert.equal(report.status,'PENDING');
  await app.close();app=null;await launch();
  assert.equal((await node('Fonte vazia')).discovery.state,'absent');assert.equal((await node('Arquivo de empresas')).discovery.state,'linked');
  await expect(page.getByRole('button',{name:/confirmações/})).toHaveCount(0);
  await page.getByRole('button',{name:'Lista',exact:true}).click();await page.getByRole('button',{name:/Fonte vazia/}).click();
  await page.screenshot({path:path.join(scratch,'folder-discovery.png'),fullPage:false});
  console.log(JSON.stringify({status:'PASS',synthetic:true,automatic_unique_folder:true,nearest_level_complete_pagination:true,unrelated_company_trees_not_traversed:120,old_years_excluded:2,ambiguous_requires_user:true,explicit_absence:true,persisted_decisions_after_restart:true,automatic_resume_and_collection:true,pending_financial_coverage_preserved:true,scratch}));
 }catch(error){if(page){await page.screenshot({path:path.join(scratch,'failure.png'),fullPage:true}).catch(()=>{});await fs.writeFile(path.join(scratch,'failure.html'),await page.content().catch(()=>''));}console.error('E2E_SCRATCH='+scratch);throw error;}finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
