const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { EligibilityHost, validateConfig, credentialsFromEnv } = require('../desktop/eligibility.cjs');

const config = { version: 1, provider_id: 'test.provider', label: 'Test provider', token_url: 'https://identity.example.test/token', clients_url: 'https://api.example.test/clients', fields: { id: 'id', tax_id: 'tax', status: 'state' }, active_value: 'active' };
const env = 'OAUTH_CLIENT_ID=synthetic-id\nOAUTH_CLIENT_SECRET="synthetic-private-secret"\nOAUTH_SCOPE=api://synthetic/.default';
async function setup(t, fetchImpl) {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'pari-eligibility-test-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const entries = [], calls = [];
  const vault = {
    list: async () => entries.map(({ value, ...entry }) => entry),
    store: async value => { const entry = { ...value, id: `credential-${entries.length + 1}`, revoked: false }; entries.push(entry); return { id: entry.id }; },
    revoke: async id => { entries.find(e => e.id === id).revoked = true; },
    withCredential: async (id, instanceId, callback) => { const entry = entries.find(e => e.id === id && e.instance_id === instanceId && !e.revoked); assert.ok(entry); return callback(entry.value); },
  };
  const engine = { request: async (op, payload) => { calls.push({ op, payload }); return op === 'source.profile.get' ? { eligibility_provider: config.provider_id } : { active: 1, decisions: 1 }; } };
  const host = new EligibilityHost({ directory, vault, engine, fetchImpl });
  await host.configure('instance-1', config);
  await host.importCredentials('instance-1', env);
  return { host, entries, calls, directory };
}
const json = (value, status = 200) => new Response(JSON.stringify(value), { status });

test('private profile rejects insecure URLs, embedded credentials and unknown settings', () => {
  for (const changed of [{ token_url: 'http://identity.example.test' }, { clients_url: 'https://user:secret@api.example.test/clients' }, { arbitrary_code: 'run' }]) assert.throws(() => validateConfig({ ...config, ...changed }));
  assert.equal(credentialsFromEnv(env).client_secret, 'synthetic-private-secret');
  assert.throws(() => credentialsFromEnv('API_CLIENT_ID=not-oauth'));
});

test('credential values stay out of provider status and local profile', async t => {
  const { host, directory, entries } = await setup(t);
  assert.equal(entries[0].purpose, 'customer-eligibility-oauth');
  assert.equal((await host.status('instance-1')).credential_active, true);
  assert.equal(JSON.stringify(await host.status('instance-1')).includes('synthetic-private-secret'), false);
  assert.equal((await fs.readFile(path.join(directory, 'instance-1.json'), 'utf8')).includes('synthetic-private-secret'), false);
});

test('complete paginated snapshot reaches trusted engine only after final page', async t => {
  let pages = 0;
  const { host, calls } = await setup(t, async (url, options) => {
    assert.equal(options.redirect, 'error');
    if (url === config.token_url) { assert.equal(options.method, 'POST'); return json({ access_token: 'synthetic-bearer-token' }); }
    pages++;
    assert.equal(options.headers.Authorization, 'Bearer synthetic-bearer-token');
    return json({ items: Array.from({ length: pages === 1 ? 25 : 1 }, (_, n) => ({ id: pages * 100 + n, tax: '04.252.011/0001-10', state: n === 0 ? 'active' : 'unverified' })), totalPages: 2 });
  });
  const result = await host.refresh('instance-1');
  const applied = calls.filter(c => c.op === 'source.eligibility.apply');
  assert.equal(pages, 2); assert.equal(applied.length, 1); assert.equal(applied[0].payload.records.length, 26);
  assert.equal(applied[0].payload.records[1].active, false);
  assert.equal(applied[0].payload.evidence_sha256.length, 64);
  assert.equal(new Date(result.valid_until) - new Date(result.checked_at), 900000);
  assert.equal(JSON.stringify(result).includes('tax'), false);
});

test('duplicate page and interrupted pagination never apply eligibility', async t => {
  const { host, calls } = await setup(t, async url => url === config.token_url ? json({ access_token: 'synthetic-bearer-token' }) : json({ items: [{ id: 1, tax: '', state: 'active' }], totalPages: 2 }));
  await assert.rejects(host.refresh('instance-1'), /duplicado/);
  assert.equal(calls.some(c => c.op === 'source.eligibility.apply'), false);
});

test('401 renews token once before retrying the same page', async t => {
  let auth = 0, pages = 0;
  const { host } = await setup(t, async url => {
    if (url === config.token_url) { auth++; return json({ access_token: 'synthetic-bearer-token' }); }
    pages++; return pages === 1 ? json({}, 401) : json([]);
  });
  await host.refresh('instance-1'); assert.equal(auth, 2); assert.equal(pages, 2);
});

test('revocation and configuration changes cannot reuse a previous secret', async t => {
  let network = 0;
  const { host, entries, calls } = await setup(t, async () => { network++; throw new Error('must not fetch'); });
  entries[0].revoked = true;
  await assert.rejects(host.refresh('instance-1'), /credencial ativa/); assert.equal(network, 0);
  await host.importCredentials('instance-1', env);
  await host.configure('instance-1', { ...config, clients_url: 'https://other.example.test/clients' });
  assert.equal((await host.status('instance-1')).credential_active, false);
  assert.equal(entries[1].revoked, true);
  assert.equal(calls.filter(c => c.op === 'source.eligibility.invalidate').length, 2);
});

test('provider error bodies and thrown transport details never reach renderer', async t => {
  const { host } = await setup(t, async () => { throw new Error('synthetic-private-secret /private/path'); });
  await assert.rejects(host.refresh('instance-1'), error => !error.message.includes('synthetic-private-secret') && !error.message.includes('/private/path'));
});
