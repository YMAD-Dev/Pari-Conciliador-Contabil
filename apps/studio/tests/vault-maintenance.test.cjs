const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { NativeVault } = require('../desktop/vault.cjs');

async function setup(t) {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'pari-vault-maintenance-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const vault = new NativeVault(directory, {});
  const active = { id: 'active', label: 'Active', instance_id: 'instance', revoked: false, encrypted: 'unchanged-ciphertext' };
  await vault.write({ schema_version: 1, entries: [active, { id: 'old', label: 'Old', instance_id: 'instance', revoked: true, encrypted: 'legacy-ciphertext-not-to-archive', value: 'never-archive-a-value' }] });
  return { vault, directory, active };
}

test('startup cleanup archives only revoked metadata and preserves active ciphertext', async t => {
  const { vault, directory, active } = await setup(t);
  assert.equal((await vault.archiveRevoked()).archived, 1);
  assert.deepEqual((await vault.read()).entries, [active]);
  const archive = JSON.parse(await fs.readFile(path.join(directory, 'revoked-references.history.json'), 'utf8'));
  assert.equal(archive.entries.length, 1);
  assert.equal(archive.entries[0].id, 'old');
  assert.equal('encrypted' in archive.entries[0], false);
  assert.equal('value' in archive.entries[0], false);
  assert.equal((await vault.archiveRevoked()).archived, 0);
});

test('interruption after history write retries without losing or duplicating references', async t => {
  const { vault, directory } = await setup(t);
  const write = vault.write.bind(vault);
  vault.write = async () => { throw new Error('simulated write failure'); };
  await assert.rejects(vault.archiveRevoked());
  assert.equal((await vault.read()).entries.length, 2);
  vault.write = write;
  await vault.archiveRevoked();
  const archive = JSON.parse(await fs.readFile(path.join(directory, 'revoked-references.history.json'), 'utf8'));
  assert.equal(archive.entries.length, 1);
  assert.equal((await vault.read()).entries.length, 1);
});

test('invalid history preserves the original active vault without destructive cleanup', async t => {
  const { vault, directory } = await setup(t);
  await fs.writeFile(path.join(directory, 'revoked-references.history.json'), 'invalid');
  const before = await fs.readFile(vault.file, 'utf8');
  await assert.rejects(vault.archiveRevoked());
  assert.equal(await fs.readFile(vault.file, 'utf8'), before);
});
