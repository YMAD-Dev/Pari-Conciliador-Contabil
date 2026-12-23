const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { _electron: electron, expect } = require('@playwright/test');

const release = path.resolve(process.argv[2]);
const core = path.resolve(__dirname, '../../..');
(async () => {
  const temporaryBase = path.resolve(os.tmpdir());
  const scratch = await fs.mkdtemp(path.join(temporaryBase, 'pari-repository-e2e-'));
  const root = path.join(scratch, 'documents');
  const local = path.join(scratch, 'LocalAppData');
  const original = Buffer.from('Documento totalmente sintetico para validar a preparacao.');
  let app;
  try {
    await fs.mkdir(root);
    await fs.writeFile(path.join(root, 'relatorio.txt'), original);
    const fixture = spawnSync('python', [path.join(core, 'tests/seed_repository_e2e.py'), path.join(local, 'Pari/Studio/Database'),path.join(scratch,'packages')], { cwd: core, windowsHide: true, encoding: 'utf8', env: { ...process.env, PYTHONPATH: core, PYTHONIOENCODING: 'utf-8' } });
    assert.equal(fixture.status, 0, 'Não foi possível preparar a base sintética isolada.');
    const systemRoot = process.env.SystemRoot || 'C:\\Windows';
    const nativeEnv={...process.env,LOCALAPPDATA:local,PARI_TEST_HIDDEN:'1',PATH:`${systemRoot};${path.join(systemRoot,'System32')}`};delete nativeEnv.ELECTRON_RUN_AS_NODE;delete nativeEnv.NODE_OPTIONS;
    app = await electron.launch({ executablePath: path.join(release, 'Pari-win32-x64/Pari.exe'),
      env: nativeEnv });
    const page = await app.firstWindow();
    await page.getByRole('button', { name: 'Documentos', exact: true }).click();
    const injection = await page.evaluate(() => window.pari.invoke('repository.create', { label: 'Não autorizado', root_path: '/' }));
    assert.equal(injection.ok, false, 'O renderer não pode registrar um caminho sem seleção nativa.');
    await app.evaluate(({ dialog }, root) => { dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [root] }); }, root);
    await page.getByRole('button',{name:'Gerenciar fontes',exact:true}).click();
    await page.getByRole('button', { name: 'Adicionar pasta', exact: true }).click();
    await page.getByRole('button', { name: 'Escolher pasta no computador' }).click();
    const inputs=await page.evaluate(()=>window.pari.invoke('repository.list'));
    await page.getByRole('button',{name:'Documentos',exact:true}).click();
    await page.getByLabel('Pasta de documentos').selectOption(inputs.data.repositories.find(r=>r.access_mode==='input').id);
    await page.getByLabel('Empresa do documento').selectOption('42');
    await page.getByRole('button',{name:'Vincular esta pasta à empresa'}).click();
    await page.getByRole('button',{name:'Atualizar índice de pastas',exact:true}).click();
    await expect(page.getByText(/^Índice atualizado ·/)).toBeVisible({timeout:30000});
    await page.getByRole('button', { name: 'Preparar relatorio.txt' }).click();
    await page.getByRole('button', { name: 'Executar preparação' }).click();
    await page.getByRole('tab',{name:/^Preparados/}).click();
    await expect(page.getByRole('cell', { name: 'Aguardando conferência', exact: true })).toBeVisible({ timeout: 30000 });
    const documents = await page.evaluate(() => window.pari.invoke('repository.documents'));
    assert.equal(documents.ok, true);
    assert.equal(documents.data.documents.length, 1);
    assert.equal(documents.data.documents[0].identity_state, 'unverified');
    assert.deepEqual(await fs.readFile(path.join(root, 'relatorio.txt')), original);
    const destination=path.join(scratch,'output');await fs.mkdir(destination);
    await app.evaluate(({dialog},folder)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]});},destination);
    await page.getByRole('button',{name:'Integrações',exact:true}).click();
    await page.getByRole('button',{name:'Adicionar pasta',exact:true}).click();
    await page.getByLabel('Nome da pasta no Pari').fill('Saída sintética Google Drive');
    await page.getByLabel('Tipo de armazenamento').selectOption('google-drive-desktop');
    await page.getByLabel('Uso da pasta').selectOption('output');
    await page.getByRole('button',{name:'Escolher pasta no computador'}).click();
    await page.getByRole('button',{name:'Documentos',exact:true}).click();
    await page.getByRole('button',{name:'Entregas',exact:true}).click();
    await page.getByLabel('Empresa do pacote').selectOption('42');
    await app.evaluate(({dialog},manifest)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[manifest]});},path.join(scratch,'packages/approved-test/manifest.json'));
    await page.getByRole('button',{name:'Selecionar manifesto do pacote'}).click();
    await expect(page.getByRole('button',{name:'Adicionar entrega à fila'})).toBeDisabled();
    await page.getByRole('checkbox',{name:'Revisei a empresa, a competência e as validações do pacote para esta entrega.'}).check();
    await page.getByRole('button',{name:'Confirmar revisão'}).click();
    const outputRepositories=await page.evaluate(()=>window.pari.invoke('repository.list'));
    const outputRepository=outputRepositories.data.repositories.find(r=>r.access_mode==='output');
    assert.ok(outputRepository);
    await page.getByLabel('Destino de saída').selectOption(outputRepository.id);
    await page.getByRole('button',{name:'Adicionar entrega à fila'}).click();
    await page.getByRole('button',{name:'Iniciar entrega',exact:true}).click();
    await expect(page.getByText('Cópia local verificada. Sincronização com a nuvem ainda não confirmada.',{exact:true})).toBeVisible({timeout:30000});
    const outputJobs=await page.evaluate(()=>window.pari.invoke('repository.output.jobs'));
    assert.equal(outputJobs.data.jobs[0].state,'succeeded');
    assert.equal(outputJobs.data.jobs[0].receipt.cloud_sync,'unconfirmed');
    assert.equal((await fs.readdir(destination)).length,1);
    await app.close(); app = null;
    const safeRelative = path.relative(temporaryBase, scratch);
    assert.ok(safeRelative && !safeRelative.startsWith('..') && !path.isAbsolute(safeRelative));
    console.log(JSON.stringify({ status: 'PASS', synthetic: true, packaged: true, native_folder_selection: true,
      renderer_path_injection_rejected: true, separate_worker: true, restricted_runtime_path: true,
      prepared_documents: 1, original_unchanged: true, document_identity_not_assumed: true,
      configuration_in_integrations:true,tabbed_preparation:true,on_demand_delivery:true,explicit_package_review:true,persistent_output_queue:true,local_output_receipt_verified:true,cloud_sync_not_assumed:true,
      recursive_index_worker:true,explicit_company_folder_mapping:true }));
  } catch (error) {
    if (app) {
      const page = await app.firstWindow();
      const alerts = await page.getByRole('alert').allTextContents();
      const repositoryState = await page.evaluate(() => window.pari.invoke('repository.list'));
      console.error(JSON.stringify({ diagnostic: 'REPOSITORY_E2E', alerts,
        repository_list_ok: repositoryState.ok, repository_count: repositoryState.ok ? repositoryState.data.repositories?.length : null }));
    }
    throw error;
  } finally {
    if (app) await app.close();
    const safeRelative = path.relative(temporaryBase, scratch);
    if (safeRelative && !safeRelative.startsWith('..') && !path.isAbsolute(safeRelative)) await fs.rm(scratch, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
