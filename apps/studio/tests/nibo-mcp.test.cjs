const test = require('node:test');
const assert = require('node:assert/strict');
const { NiboMcp, validState, officialFetch } = require('../desktop/nibo-mcp.cjs');

test('OAuth state must match exactly and unapproved origins never receive requests', async () => {
  assert.equal(validState('same', 'same'), true);
  assert.equal(validState('wrong', 'same'), false);
  assert.equal(validState(null, 'same'), false);
  await assert.rejects(officialFetch('https://example.org/mcp'), /ORIGIN_REJECTED/);
});

test('background workflow cannot open OAuth browser or register a new application', async () => {
  let browserCalls=0;
  const vault={list:async()=>[]};
  const mcp=new NiboMcp({vault,openExternal:async()=>{browserCalls++;}});
  await mcp.start('background-instance',{interactive:false});
  await mcp.sessions.get('background-instance').task;
  assert.notEqual(mcp.status('background-instance').status,'connected');
  assert.equal(browserCalls,0);
});

test('OAuth PKCE, localhost callback, MCP discovery, client listing and disconnect', async () => {
  const originalFetch = global.fetch;
  const entries = []; const calls = []; let authorize;
  const browser = new Promise(resolve => { authorize = resolve; });
  const json = body => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
  global.fetch = async (input, init = {}) => {
    const url = new URL(String(input));
    if (url.hostname === 'localhost') return originalFetch(input, init);
    calls.push({ url: url.origin + url.pathname, init });
    if (url.pathname.includes('oauth-protected-resource')) return json({ resource: 'https://mcp-contador.nibo.com.br/mcp', authorization_servers: ['https://passport.nibo.com.br'], scopes_supported: ['openid', 'offline_access'] });
    if (url.pathname.includes('oauth-authorization-server')) return json({ issuer: 'https://passport.nibo.com.br', authorization_endpoint: 'https://passport.nibo.com.br/Authorize', token_endpoint: 'https://passport.nibo.com.br/token', registration_endpoint: 'https://passport.nibo.com.br/register', response_types_supported: ['code'], code_challenge_methods_supported: ['S256'], token_endpoint_auth_methods_supported: ['none'] });
    if (url.pathname === '/register') {
      const body = JSON.parse(init.body);
      assert.equal(new URL(body.redirect_uris[0]).hostname, 'localhost');
      return json({ ...body, client_id: 'synthetic-client' });
    }
    if (url.pathname === '/token') {
      assert.ok(new URLSearchParams(init.body).get('code_verifier'));
      return json({ access_token: 'synthetic-access-secret', token_type: 'Bearer', refresh_token: 'synthetic-refresh-secret', expires_in: 3600 });
    }
    if (url.pathname === '/mcp') {
      if (init.method !== 'POST') return new Response(null, { status: 405 });
      const rpc = JSON.parse(init.body);
      if (rpc.id === undefined) return new Response(null, { status: 202 });
      const result = rpc.method === 'initialize' ? { protocolVersion: rpc.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'test-nibo', version: '1.0.0' } }
        : rpc.method === 'tools/list' ? { tools: [{ name: 'listar_clientes', inputSchema: { type: 'object' } }, { name: 'excluir_cliente', inputSchema: { type: 'object' } }] }
        : { content: [{ type: 'text', text: 'synthetic-client-list' }] };
      if (rpc.method === 'tools/call') assert.equal(rpc.params.name, 'listar_clientes');
      return json({ jsonrpc: '2.0', id: rpc.id, result });
    }
    throw new Error('Unexpected test URL');
  };
  const vault = {
    list: async () => entries,
    store: async entry => { const saved = { ...entry, id: String(entries.length) }; entries.push(saved); return { id: saved.id }; },
    revoke: async id => { entries.find(e => e.id === id).revoked = true; },
    withCredential: async (id, instanceId, callback) => {
      const entry = entries.find(e => e.id === id && e.instance_id === instanceId && !e.revoked);
      assert.ok(entry); return callback(entry.value);
    },
  };
  const mcp = new NiboMcp({ vault, openExternal: async url => authorize(new URL(url)) });
  try {
    await mcp.start('instance');
    const url = await Promise.race([browser, mcp.sessions.get('instance').task.then(() => { throw new Error('Auth stopped before browser: ' + JSON.stringify(calls.map(c => c.url))); })]);
    assert.equal(url.searchParams.get('code_challenge_method'), 'S256');
    assert.ok(url.searchParams.get('code_challenge'));
    const callback = new URL(url.searchParams.get('redirect_uri'));
    callback.searchParams.set('state', 'wrong'); callback.searchParams.set('code', 'synthetic-code');
    assert.equal((await originalFetch(callback)).status, 400);
    callback.searchParams.set('state', url.searchParams.get('state'));
    assert.equal((await originalFetch(callback)).status, 200);
    await mcp.sessions.get('instance').task;
    assert.equal(mcp.status('instance').status, 'connected');
    assert.equal(mcp.status('instance').tools.length, 2);
    assert.equal(JSON.stringify(mcp.status('instance')).includes('synthetic-access-secret'), false);
    assert.match(JSON.stringify(await mcp.clients('instance')), /synthetic-client-list/);
    await mcp.disconnect('instance');
    assert.ok(entries.every(e => e.revoked));
    assert.equal(mcp.status('instance').status, 'disconnected');
    await assert.rejects(mcp.clients('instance'), /primeiro/);
  } finally {
    await mcp.disconnect('instance');
    global.fetch = originalFetch;
  }
});
