const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { _electron: electron } = require('@playwright/test');

const release = process.argv[2] || process.env.PARI_RELEASE_DIR;
if (!release) throw new Error('Informe a pasta portátil recém-gerada como argumento.');
const executable = path.join(release, 'Pari-win32-x64', 'Pari.exe');
const secretFixture = 'PARI-SYNTHETIC-SECRET-DO-NOT-STORE-PLAINTEXT';
const localAppData = path.join(os.tmpdir(), `pari-e2e-${process.pid}`);

async function launch() {
  const systemRoot = process.env.SystemRoot || 'C:\\Windows';
  return electron.launch({ executablePath: executable, env: {
    ...process.env, LOCALAPPDATA: localAppData, PARI_TEST_HIDDEN: '1', PATH: `${systemRoot};${path.join(systemRoot, 'System32')}`,
  } });
}

(async () => {
  let application;
  try {
    application = await launch();
    let page = await application.firstWindow();
    const snapshotResult = await page.evaluate(() => window.pari.invoke('app.snapshot'));
    assert.equal(snapshotResult.ok, true);
    assert.equal(snapshotResult.data.native.packaged, true);
    assert.equal(snapshotResult.data.native.vault_available, true, 'O cofre do sistema deve estar disponível no Windows.');

    await page.getByLabel('Nome do espaço').fill('Teste portátil Pari');
    await page.getByRole('button', { name: 'Continuar' }).click();
    await page.getByRole('button', { name: 'Continuar' }).click();
    await page.getByRole('button', { name: 'Concluir configuração' }).click();
    await page.getByRole('button', { name: 'Conectar fonte' }).click();
    await page.getByRole('tab', { name: /Catálogo/ }).click();
    await page.getByRole('button', { name: 'Adicionar', exact: true }).first().click();
    await page.getByRole('dialog').getByRole('button', { name: 'Adicionar conexão' }).click();
    await page.getByRole('button', { name: 'Cofre de credenciais' }).click();
    await page.getByRole('button', { name: 'Adicionar credencial' }).click();
    await page.getByLabel('Nome da credencial').fill('Token de teste sintético');
    await page.getByLabel('Valor da credencial').fill(secretFixture);
    await page.getByRole('button', { name: 'Salvar no cofre' }).click();
    await page.getByText('Referência salva no cofre do sistema.').waitFor();

    const dataDirectory = await application.evaluate(({ app }) => app.getPath('userData'));
    const vaultFile = path.join(dataDirectory, 'Vault', 'credentials.encrypted.json');
    let vault = JSON.parse(await fs.readFile(vaultFile, 'utf8'));
    assert.equal(vault.entries.length, 1);
    assert.equal(JSON.stringify(vault).includes(secretFixture), false, 'O arquivo persistido não pode conter o segredo em texto claro.');
    assert.ok(vault.entries[0].encrypted, 'A credencial deve ter ciphertext do armazenamento seguro do SO.');

    await application.close();
    application = await launch();
    page = await application.firstWindow();
    const persisted = await page.evaluate(() => window.pari.invoke('app.snapshot'));
    assert.equal(persisted.data.preferences.workspace_name, 'Teste portátil Pari');
    assert.equal(persisted.data.instances.length, 1);
    assert.equal(persisted.data.credentials.length, 1);

    await page.getByRole('button', { name: 'Cofre de credenciais' }).click();
    await page.getByRole('button', { name: 'Revogar' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Revogar credencial' }).click();
    await page.getByText('Credencial revogada.').waitFor();
    await page.getByRole('heading', { name: 'Nenhuma credencial ativa' }).waitFor();
    assert.equal(await page.getByRole('cell', { name: 'Revogada', exact: true }).count(), 0);
    vault = JSON.parse(await fs.readFile(vaultFile, 'utf8'));
    assert.equal(vault.entries[0].revoked, true);
    assert.equal(Object.hasOwn(vault.entries[0], 'encrypted'), false, 'Revogar remove o ciphertext ativo.');
    await application.close();
    application = await launch();
    await application.firstWindow();
    const compacted = JSON.parse(await fs.readFile(vaultFile, 'utf8'));
    const archive = JSON.parse(await fs.readFile(path.join(dataDirectory, 'Vault', 'revoked-references.history.json'), 'utf8'));
    assert.equal(compacted.entries.length, 0);
    assert.equal(archive.entries.length, 1);
    assert.equal(Object.hasOwn(archive.entries[0], 'encrypted'), false);
    await application.close();
    application = null;
    console.log(JSON.stringify({ status: 'PASS', checks: ['portable-launch', 'local-persistence', 'os-encrypted-vault', 'secret-absent-from-disk', 'credential-revocation'], native: 'Windows safeStorage' }));
  } finally {
    if (application) await application.close().catch(() => {});
    await fs.rm(localAppData, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
