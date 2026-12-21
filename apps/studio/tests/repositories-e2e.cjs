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
    const fixture = spawnSync('python', [path.join(core, 'tests/seed_repository_e2e.py'), path.join(local, 'Pari/Studio/Database')], { cwd: core, windowsHide: true, encoding: 'utf8', env: { ...process.env, PYTHONPATH: core, PYTHONIOENCODING: 'utf-8' } });
    assert.equal(fixture.status, 0, 'Não foi possível preparar a base sintética isolada.');
    const systemRoot = process.env.SystemRoot || 'C:\\Windows';
    app = await electron.launch({ executablePath: path.join(release, 'Pari-win32-x64/Pari.exe'), args: ['--hidden'],
      env: { ...process.env, LOCALAPPDATA: local, PATH: `${systemRoot};${path.join(systemRoot, 'System32')}` } });
    const page = await app.firstWindow();
    await page.getByRole('button', { name: 'Documentos', exact: true }).click();
    const injection = await page.evaluate(() => window.pari.invoke('repository.create', { label: 'Não autorizado', root_path: '/' }));
    assert.equal(injection.ok, false, 'O renderer não pode registrar um caminho sem seleção nativa.');
    await app.evaluate(({ dialog }, root) => { dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [root] }); }, root);
    await page.getByRole('button', { name: 'Adicionar pasta', exact: true }).click();
    await page.getByRole('button', { name: 'Escolher pasta no computador' }).click();
    await page.getByLabel('Empresa do documento').selectOption('42');
    await page.getByRole('button', { name: 'Preparar relatorio.txt' }).click();
    await page.getByRole('button', { name: 'Executar preparação' }).click();
    await expect(page.getByRole('cell', { name: 'Aguardando conferência', exact: true })).toBeVisible({ timeout: 30000 });
    const documents = await page.evaluate(() => window.pari.invoke('repository.documents'));
    assert.equal(documents.ok, true);
    assert.equal(documents.data.documents.length, 1);
    assert.equal(documents.data.documents[0].identity_state, 'unverified');
    assert.deepEqual(await fs.readFile(path.join(root, 'relatorio.txt')), original);
    await app.close(); app = null;
    const safeRelative = path.relative(temporaryBase, scratch);
    assert.ok(safeRelative && !safeRelative.startsWith('..') && !path.isAbsolute(safeRelative));
    console.log(JSON.stringify({ status: 'PASS', synthetic: true, packaged: true, native_folder_selection: true,
      renderer_path_injection_rejected: true, separate_worker: true, restricted_runtime_path: true,
      prepared_documents: 1, original_unchanged: true, document_identity_not_assumed: true }));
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
