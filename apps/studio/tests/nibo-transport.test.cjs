const test = require('node:test');
const assert = require('node:assert/strict');
const { NIBO_ORIGIN, NIBO_SCHEDULES_PATH, NiboHostTransport } = require('../desktop/nibo-transport.cjs');

function jsonResponse(value, { status = 200, chunks = null, contentLength = null } = {}) {
  const encoded = new TextEncoder().encode(JSON.stringify(value));
  const values = chunks ?? [encoded];
  let index = 0;
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: name => name.toLowerCase() === 'content-length' ? contentLength : null },
    body: {
      getReader: () => ({
        read: async () => index < values.length ? { done: false, value: values[index++] } : { done: true },
        cancel: async () => { index = values.length; },
        releaseLock() {},
      }),
    },
  };
}

test('uses fixed Nibo origin/path, vault-scoped ApiToken and rejects redirects', async () => {
  let vaultScope;
  let request;
  const transport = new NiboHostTransport({
    vault: { withCredential: async (id, instance, callback) => { vaultScope = [id, instance]; return callback('test-secret'); } },
    fetchImpl: async (url, options) => { request = { url, options }; return jsonResponse({ items: [] }); },
  });
  const result = await transport.getSchedules({ instanceId: 'instance-1', credentialId: 'credential-1', query: { '$top': '1' } });
  assert.deepEqual(result, { items: [] });
  assert.deepEqual(vaultScope, ['credential-1', 'instance-1']);
  assert.equal(request.url.origin, NIBO_ORIGIN);
  assert.equal(request.url.pathname, NIBO_SCHEDULES_PATH);
  assert.equal(request.url.searchParams.get('$top'), '1');
  assert.equal(request.options.headers.ApiToken, 'test-secret');
  assert.equal(request.options.redirect, 'error');
  assert.equal(request.options.method, 'GET');
});

test('rejects unapproved query parameters before accessing the vault', async () => {
  let accessed = false;
  const transport = new NiboHostTransport({ vault: { withCredential: async () => { accessed = true; } }, fetchImpl: async () => {} });
  await assert.rejects(() => transport.getSchedules({ instanceId: 'instance-1', credentialId: 'credential-1', query: { url: 'https://evil.invalid' } }), /INVALID_QUERY/);
  assert.equal(accessed, false);
});

test('bounds the response body and sanitizes provider errors', async () => {
  const payload = { items: [{ scheduleId: 'x'.repeat(100) }] };
  const encoded = new TextEncoder().encode(JSON.stringify(payload));
  const chunks = [encoded.slice(0, 30), encoded.slice(30)];
  const ok = new NiboHostTransport({ vault: { withCredential: (_id, _instance, callback) => callback('secret') }, fetchImpl: async () => jsonResponse(payload, { chunks }) });
  await assert.rejects(() => ok.getSchedules({ instanceId: 'instance-1', credentialId: 'credential-1', query: {}, maxResponseBytes: 32 }), /RESPONSE_TOO_LARGE/);

  const denied = new NiboHostTransport({ vault: { withCredential: (_id, _instance, callback) => callback('secret') }, fetchImpl: async () => jsonResponse({}, { status: 401 }) });
  await assert.rejects(() => denied.getSchedules({ instanceId: 'instance-1', credentialId: 'credential-1', query: {} }), /UPSTREAM_AUTHORIZATION_FAILED/);
});

test('does not expose credential resolution errors', async () => {
  const transport = new NiboHostTransport({ vault: { withCredential: async () => { throw new Error('private path / token secret'); } }, fetchImpl: async () => {} });
  await assert.rejects(() => transport.getSchedules({ instanceId: 'instance-1', credentialId: 'credential-1', query: {} }), error => {
    assert.equal(error.message, 'CREDENTIAL_UNAVAILABLE');
    assert.doesNotMatch(error.message, /private|secret/);
    return true;
  });
});
