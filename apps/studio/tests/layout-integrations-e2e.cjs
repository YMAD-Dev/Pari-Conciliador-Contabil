const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..'),release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-layout-'));const local=path.join(scratch,'LocalAppData');let app,page;
 try{
  const seeded=spawnSync('python',[path.join(core,'tests/seed_repository_e2e.py'),path.join(local,'Pari/Studio/Database')],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(seeded.status,0,seeded.stderr);
  const env={...process.env,LOCALAPPDATA:local};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
  app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();
  const menu=page.getByRole('navigation',{name:'Navegação principal'});
  for(const name of ['Conciliações','Integrações','Documentos','Documentos fiscais','Cofre de credenciais','Configurações','Visão geral']){
   await menu.getByRole('button',{name,exact:true}).click();
   await expect(menu.getByRole('button',{name,exact:true})).toHaveAttribute('aria-current','page');await expect(menu).toHaveCount(1);await expect(page.locator('body')).toHaveCSS('background-color','rgb(8, 20, 38)');await page.screenshot({path:path.join(scratch,`palette-${name}.png`),fullPage:false});
   await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();await expect(page.locator('.sidebar,.topbar')).toHaveCount(0);
  }
  await page.locator('main').evaluate(el=>{el.style.minHeight='2400px';el.focus();});
  await page.evaluate(()=>window.scrollTo(0,400));
  const opener=menu.getByRole('button',{name:'Abrir navegação'});await expect(opener).toBeVisible();
  await opener.click();await menu.getByRole('button',{name:'Integrações'}).focus();await page.keyboard.press('Escape');
  await expect(opener).toBeFocused();await page.evaluate(()=>window.scrollTo(0,280));
  await expect.poll(()=>page.evaluate(()=>window.scrollY)).toBe(280);
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(opener).toBeFocused();await expect(opener).toHaveAttribute('aria-expanded','false');
  await expect(menu.getByRole('button',{name:'Integrações'})).toHaveCount(0);
  await page.keyboard.press('Enter');await expect(menu.getByRole('button',{name:'Integrações'})).toBeVisible();
  await page.screenshot({path:path.join(scratch,'navigation-native.png'),fullPage:false});
  await menu.getByRole('button',{name:'Conciliações',exact:true}).click();
  const canvas=await page.locator('.workflow-canvas').boundingBox();assert.equal(canvas.x,0);assert.equal(canvas.y,0);
  await expect(menu).toBeVisible();await page.screenshot({path:path.join(scratch,'navigation-workflow-native.png'),fullPage:false});
  await menu.getByRole('button',{name:'Integrações',exact:true}).click();
  await page.getByRole('tab',{name:/Cat/}).click();
  await page.getByRole('article').filter({hasText:'Alterdata PostgreSQL'}).getByRole('button',{name:'Adicionar',exact:true}).click();
  const dialog=page.getByRole('dialog');await expect(dialog).toHaveCSS('background-color','rgb(17, 36, 73)');
  await expect(dialog.locator('form')).toHaveClass(/pari-form/);await expect(dialog.getByLabel('Servidor ou IP')).toBeVisible();
  await expect(dialog.locator('.form-actions')).toHaveCSS('border-top-width','1px');
  await dialog.getByRole('button',{name:'Detalhes tecnicos'}).click();await expect(dialog.locator('.connector-advanced')).toHaveCSS('background-color','rgb(12, 29, 56)');
  await page.screenshot({path:path.join(scratch,'forms-native.png'),fullPage:false});
  await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();await page.getByRole('tab',{name:/Minhas/}).click();await page.getByRole('button',{name:/Detalhes de/}).first().click();await expect(page.getByRole('dialog')).toHaveClass(/integration-drawer/);await page.screenshot({path:path.join(scratch,'integration-drawer.png'),fullPage:false});await page.getByRole('button',{name:'Fechar detalhes',exact:true}).click();
  console.log(JSON.stringify({mascot_palette:true,drawer_verified:true,advanced_contrast:true,forms_shared:true,dark_form_dialog:true,grouped_fields:true,footer_actions:true,status:'PASS',synthetic:true,packaged:true,seven_pages:true,single_navigation:true,old_menus_removed:true,keyboard_expand:true,manual_collapse_survives_upward_scroll:true,workflow_full_viewport:true,scratch}));
 }catch(error){if(page)await page.screenshot({path:path.join(scratch,'failure.png'),fullPage:true}).catch(()=>{});console.error('E2E_SCRATCH='+scratch);throw error;}finally{if(app)await app.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
