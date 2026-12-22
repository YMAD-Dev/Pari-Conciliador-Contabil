const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..'),release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-navigation-'));const local=path.join(scratch,'LocalAppData');let app,page;
 try{
  const seeded=spawnSync('python',[path.join(core,'tests/seed_repository_e2e.py'),path.join(local,'Pari/Studio/Database')],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(seeded.status,0,seeded.stderr);
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();
  const menu=page.getByRole('navigation',{name:'Navegação principal'});
  for(const name of ['Conciliações','Integrações','Documentos','Documentos fiscais','Cofre de credenciais','Configurações','Visão geral']){
   await menu.getByRole('button',{name,exact:true}).click();
   await expect(menu.getByRole('button',{name,exact:true})).toHaveAttribute('aria-current','page');await expect(menu).toHaveCount(1);
   await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();await expect(page.locator('.sidebar,.topbar')).toHaveCount(0);
  }
  await menu.getByRole('button',{name:'Recolher navegação'}).click();
  await expect(menu.getByRole('button',{name:'Integrações'})).toHaveCount(0);
  await page.keyboard.press('Enter');await expect(menu.getByRole('button',{name:'Integrações'})).toBeVisible();
  await page.screenshot({path:path.join(scratch,'navigation-native.png'),fullPage:false});
  await menu.getByRole('button',{name:'Conciliações',exact:true}).click();
  const canvas=await page.locator('.workflow-canvas').boundingBox();assert.equal(canvas.x,0);assert.equal(canvas.y,0);
  await expect(menu).toBeVisible();await page.screenshot({path:path.join(scratch,'navigation-workflow-native.png'),fullPage:false});
  console.log(JSON.stringify({status:'PASS',synthetic:true,packaged:true,seven_pages:true,single_navigation:true,old_menus_removed:true,keyboard_expand:true,workflow_full_viewport:true,scratch}));
 }catch(error){if(page)await page.screenshot({path:path.join(scratch,'failure.png'),fullPage:true}).catch(()=>{});console.error('E2E_SCRATCH='+scratch);throw error;}finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
