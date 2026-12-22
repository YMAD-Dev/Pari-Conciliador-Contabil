const http = require('node:http');
const { randomBytes, timingSafeEqual } = require('node:crypto');
const { Client } = require('@modelcontextprotocol/sdk/client/index.js');
const { StreamableHTTPClientTransport } = require('@modelcontextprotocol/sdk/client/streamableHttp.js');
const { auth } = require('@modelcontextprotocol/sdk/client/auth.js');

const MCP_URL = 'https://mcp-contador.nibo.com.br/mcp';
const RESOURCE_METADATA = new URL('https://mcp-contador.nibo.com.br/.well-known/oauth-protected-resource');
const VAULT_LABEL = 'Nibo Contador OAuth';
const ALLOWED_ORIGINS = new Set(['https://mcp-contador.nibo.com.br', 'https://passport.nibo.com.br']);

// Discovery, registration and refresh are performed only against official hosts.
async function officialFetch(input, init = {}) {
  const url = new URL(typeof input === 'string' || input instanceof URL ? input : input.url);
  if (!ALLOWED_ORIGINS.has(url.origin) || url.username || url.password) throw new Error('NIBO_ORIGIN_REJECTED');
  const response = await fetch(input, { ...init, redirect: 'error', signal: AbortSignal.any([
    AbortSignal.timeout(20000), ...(init.signal ? [init.signal] : []),
  ]) });
  return response;
}

function validState(actual, expected) {
  if (typeof actual !== 'string') return false;
  const a = Buffer.from(actual); const b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

class NiboMcp {
  constructor({ vault, openExternal }) {
    this.vault = vault;
    this.openExternal = openExternal;
    this.sessions = new Map();
  }

  status(id) {
    const s = this.sessions.get(id);
    return { status: s?.status || 'disconnected', message: s?.message || 'Conecte sua conta para autorizar o Pari.',
      endpoint: MCP_URL, tools: s?.tools?.map(t => ({ name: t.name, description: t.description || '' })) || [] };
  }

  async start(id, {interactive=true}={}) {
    const existing = this.sessions.get(id);
    if (existing && ['connecting', 'waiting', 'connected'].includes(existing.status)) return this.status(id);
    const s = { status: 'connecting', message: 'Preparando acesso ao Nibo...', tools: [] };
    this.sessions.set(id, s);
    s.task = this.connect(id, s, {interactive}).catch(() => {
      if (this.sessions.get(id) !== s) return;
      s.status = 'error';
      s.message = 'Nao foi possivel concluir a conexao MCP. Confira o login e a autorizacao do Nibo e tente novamente.';
    }).finally(() => { clearTimeout(s.timer); s.server?.close(); });
    return this.status(id);
  }

  async connect(id, s, {interactive=true}={}) {
    let bundle = {};
    const active = (await this.vault.list()).filter(c => c.instance_id === id && c.label === VAULT_LABEL && !c.revoked);
    if (active.length) bundle = await this.vault.withCredential(active.at(-1).id, id, raw => JSON.parse(raw));
    if(!interactive&&(!bundle.tokens||!bundle.client))throw Error('NIBO_AUTH_REQUIRED');
    let currentRef = active.at(-1)?.id;
    const persist = async () => {
      if (this.sessions.get(id) !== s) throw new Error('NIBO_CANCELLED');
      const previous = currentRef;
      const saved = await this.vault.store({ label: VAULT_LABEL, instance_id: id, value: JSON.stringify(bundle) });
      currentRef = saved.id;
      if (previous) await this.vault.revoke(previous);
    };
    const state = randomBytes(32).toString('base64url');
    let resolveCode; let rejectCode;
    const callback = new Promise((resolve, reject) => { resolveCode = resolve; rejectCode = reject; });
    // Mark rejection handled even while discovery is in progress.
    callback.catch(() => {});
    s.server = http.createServer((req, res) => {
      const url = new URL(req.url, 'http://localhost');
      res.setHeader('Cache-Control', 'no-store');
      res.setHeader('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'");
      if (req.method !== 'GET' || url.pathname !== '/callback' || !validState(url.searchParams.get('state'), state)) {
        res.writeHead(400); res.end('Solicitacao invalida. Volte ao Pari.'); return;
      }
      if (url.searchParams.has('error') || !url.searchParams.get('code')) {
        res.end('Acesso nao autorizado. Volte ao Pari.'); rejectCode(new Error('NIBO_DENIED')); return;
      }
      res.end('Autorizacao recebida. Volte ao Pari para conferir a conexao.');
      resolveCode(url.searchParams.get('code'));
      s.server.close();
    });
    const previousPort = bundle.redirectUrl ? Number(new URL(bundle.redirectUrl).port) : 0;
    const listen = port => new Promise((resolve, reject) => {
      s.server.once('error', reject);
      s.server.listen(port, 'localhost', () => { s.server.removeListener('error', reject); resolve(); });
    });
    try { await listen(previousPort); }
    catch { await listen(0); }
    const redirectUrl = `http://localhost:${s.server.address().port}/callback`;
    s.cancel = () => rejectCode(new Error('NIBO_CANCELLED'));
    // A new ephemeral loopback port needs a matching registered redirect URI.
    if (bundle.redirectUrl !== redirectUrl) { if(!interactive)throw Error('NIBO_AUTH_REQUIRED');delete bundle.client; delete bundle.tokens; bundle.redirectUrl = redirectUrl; }
    s.timer = setTimeout(() => { rejectCode(new Error('NIBO_AUTH_TIMEOUT')); s.server.close(); }, 5 * 60 * 1000);
    let verifier;
    const provider = {
      redirectUrl,
      clientMetadata: { client_name: 'Pari Contabil', redirect_uris: [redirectUrl],
        grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'],
        token_endpoint_auth_method: 'none', scope: 'openid email profile offline_access' },
      state: () => state,
      clientInformation: () => bundle.client,
      saveClientInformation: async info => { bundle.client = info; await persist(); },
      tokens: async () => {
        if (currentRef && !(await this.vault.list()).some(c => c.id === currentRef && c.instance_id === id && !c.revoked)) {
          throw new Error('NIBO_CREDENTIAL_REVOKED');
        }
        return bundle.tokens;
      },
      saveTokens: async tokens => { bundle.tokens = tokens; await persist(); },
      saveCodeVerifier: value => { verifier = value; },
      codeVerifier: () => verifier,
      invalidateCredentials: async scope => {
        if (scope === 'all' || scope === 'tokens') delete bundle.tokens;
        if (scope === 'all' || scope === 'client') delete bundle.client;
        await persist();
      },
      redirectToAuthorization: async url => {
        if(!interactive)throw Error('NIBO_AUTH_REQUIRED');
        if (url.origin !== 'https://passport.nibo.com.br') throw new Error('NIBO_AUTH_ORIGIN_REJECTED');
        s.status = 'waiting'; s.message = 'Entre na sua conta Nibo no navegador e autorize o Pari.';
        await this.openExternal(url.href);
      },
    };
    // Explicit discovery is needed because this endpoint can answer 403 (rather than 401) before login.
    let result = await auth(provider, { serverUrl: new URL(MCP_URL), resourceMetadataUrl: RESOURCE_METADATA, fetchFn: officialFetch });
    if (result === 'REDIRECT') {
      const code = await callback;
      result = await auth(provider, { serverUrl: new URL(MCP_URL), resourceMetadataUrl: RESOURCE_METADATA,
        authorizationCode: code, fetchFn: officialFetch });
    }
    if (result !== 'AUTHORIZED' || this.sessions.get(id) !== s) throw new Error('NIBO_NOT_AUTHORIZED');
    s.transport = new StreamableHTTPClientTransport(new URL(MCP_URL), { authProvider: provider, fetch: officialFetch });
    s.client = new Client({ name: 'pari-studio', version: '0.1.0' }, { capabilities: {} });
    await s.client.connect(s.transport);
    let cursor;
    for (let page = 0; page < 20; page++) {
      const list = await s.client.listTools(cursor ? { cursor } : undefined);
      s.tools.push(...list.tools);
      if (!list.nextCursor) break;
      if (list.nextCursor === cursor || page === 19) throw new Error('NIBO_TOOLS_LIMIT');
      cursor = list.nextCursor;
    }
    s.status = 'connected'; s.message = `Conectado ao Nibo Contador. ${s.tools.length} ferramentas disponiveis.`;
  }

  async clients(id) {
    const s = this.sessions.get(id);
    if (!s || s.status !== 'connected') throw new Error('Conecte sua conta Nibo primeiro.');
    // Listing clients is the only business tool callable by this version.
    const tool = s.tools.find(t => ['listar_clientes', 'list_clients'].includes(t.name));
    if (!tool) throw new Error('O servidor nao anunciou uma ferramenta de listagem de clientes compativel.');
    try {
      const result = await s.client.callTool({ name: tool.name, arguments: {} });
      if (result.isError) throw new Error('NIBO_TOOL_FAILED');
      return { content: result.content };
    } catch { s.status = 'error'; s.message = 'A consulta falhou. Reconecte sua conta para validar a autorizacao.'; throw new Error('Nao foi possivel consultar os clientes no MCP do Nibo.'); }
  }

  async disconnect(id) {
    const s = this.sessions.get(id);
    this.sessions.delete(id);
    clearTimeout(s?.timer); s?.cancel?.(); s?.server?.close();
    await s?.client?.close().catch(() => {});
    for (const c of await this.vault.list()) {
      if (c.instance_id === id && c.label === VAULT_LABEL && !c.revoked) await this.vault.revoke(c.id);
    }
    return this.status(id);
  }
}

module.exports = { NiboMcp, MCP_URL, validState, officialFetch };
