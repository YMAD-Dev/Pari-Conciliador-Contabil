const fs = require('node:fs/promises');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');

function validateConfig(value) {
  const keys = ['version', 'provider_id', 'label', 'token_url', 'clients_url', 'fields', 'active_value'];
  if (!value || Object.keys(value).sort().join('|') !== keys.sort().join('|') || value.version !== 1
      || !/^[a-z][a-z0-9.-]{2,79}$/.test(value.provider_id) || typeof value.label !== 'string'
      || !value.label.trim() || value.label.length > 70 || /[\x00-\x1f]/.test(value.label)
      || typeof value.active_value !== 'string' || !value.active_value || value.active_value.length > 80) throw new Error('Perfil do provedor invalido.');
  for (const field of ['token_url', 'clients_url']) {
    const url = new URL(value[field]);
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || value[field].length > 2048) throw new Error('O provedor precisa de enderecos HTTPS sem credenciais.');
  }
  if (!value.fields || Object.keys(value.fields).sort().join('|') !== 'id|status|tax_id'
      || Object.values(value.fields).some(v => typeof v !== 'string' || !/^[A-Za-z][A-Za-z0-9_]{0,79}$/.test(v))) throw new Error('Campos do provedor invalidos.');
  return value;
}

function credentialsFromEnv(text) {
  const env = {};
  for (const line of text.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const match = line.match(/^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
    if (!match) continue;
    let value = match[2].trim();
    if (value.length > 1 && ['"', "'"].includes(value[0]) && value.at(-1) === value[0]) value = value.slice(1, -1);
    env[match[1]] = value;
  }
  const first = names => names.map(name => env[name]).find(Boolean);
  const result = {
    client_id: first(['OAUTH_CLIENT_ID', 'AZURE_CLIENT_ID', 'CLIENT_ID']),
    client_secret: first(['OAUTH_CLIENT_SECRET', 'AZURE_CLIENT_SECRET', 'CLIENT_SECRET']),
    scope: first(['OAUTH_SCOPE', 'SCOPE']),
  };
  if (Object.values(result).some(v => typeof v !== 'string' || !v || v.length > 8000)) throw new Error('O arquivo precisa conter identificador OAuth, segredo e escopo.');
  return result;
}

class EligibilityHost {
  constructor({ directory, vault, engine, fetchImpl = fetch }) {
    this.directory = directory; this.vault = vault; this.engine = engine; this.fetch = fetchImpl;
  }
  file(id) {
    if (typeof id !== 'string' || !/^[a-zA-Z0-9-]{1,100}$/.test(id)) throw new Error('Conexao invalida.');
    return path.join(this.directory, `${id}.json`);
  }
  async read(id) {
    try {
      const file = this.file(id), stat = await fs.lstat(file);
      if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 20000) throw new Error('Perfil local invalido.');
      const stored = JSON.parse(await fs.readFile(file, 'utf8'));
      validateConfig(stored.config);
      return stored;
    } catch (error) { if (error.code === 'ENOENT') return null; throw new Error('Nao foi possivel abrir o perfil privado do provedor.'); }
  }
  async write(id, stored) {
    await fs.mkdir(this.directory, { recursive: true });
    const file = this.file(id), temporary = `${file}.${randomUUID()}.tmp`;
    await fs.writeFile(temporary, JSON.stringify(stored), { encoding: 'utf8', flag: 'wx', mode: 0o600 });
    await fs.rename(temporary, file);
  }
  async status(id) {
    const stored = await this.read(id);
    if (!stored) return { configured: false, credential_active: false };
    const credential = (await this.vault.list()).find(c => c.id === stored.credential_id && c.instance_id === id && !c.revoked);
    return { configured: true, credential_active: Boolean(credential), provider_label: stored.config.label, provider_id: stored.config.provider_id };
  }
  async configure(id, config) {
    validateConfig(config);
    const profile = await this.engine.request('source.profile.get', { id });
    const prior = await this.read(id);
    // A new origin, field rule or provider must never inherit the previous secret.
    const unchanged = prior && JSON.stringify(prior.config) === JSON.stringify(config);
    if (profile.eligibility_provider !== config.provider_id) await this.engine.request('source.profile.import', { id, profile: { ...profile, eligibility_provider: config.provider_id } });
    if (!unchanged) await this.engine.request('source.eligibility.invalidate', { id });
    await this.write(id, { config, credential_id: unchanged ? prior.credential_id : null });
    if (!unchanged && prior?.credential_id) await this.vault.revoke(prior.credential_id).catch(() => {});
    return this.status(id);
  }
  async importCredentials(id, text) {
    const stored = await this.read(id);
    if (!stored) throw new Error('Importe primeiro o perfil privado do provedor.');
    const credentials = credentialsFromEnv(text);
    const result = await this.vault.store({ label: `${stored.config.label} OAuth`, instance_id: id, purpose: 'customer-eligibility-oauth', value: JSON.stringify(credentials) });
    const previous = stored.credential_id;
    stored.credential_id = result.id;
    try { await this.write(id, stored); }
    catch (error) { await this.vault.revoke(result.id); throw error; }
    if (previous) await this.vault.revoke(previous).catch(() => {});
    return this.status(id);
  }
  async json(url, options = {}) {
    try {
      const response = await this.fetch(url, { ...options, redirect: 'error', signal: AbortSignal.timeout(20000) });
      if (!response.ok) {
        const error = new Error('O provedor recusou a consulta. Confira as credenciais e a permissao da API.');
        error.unauthorized = response.status === 401;
        throw error;
      }
      const reader = response.body.getReader(); const chunks = []; let size = 0;
      try {
        for (;;) {
          const { done, value } = await reader.read(); if (done) break;
          size += value.byteLength;
          if (size > 1048576) { await reader.cancel(); throw new Error('Resposta do provedor muito grande.'); }
          chunks.push(Buffer.from(value));
        }
      } finally { reader.releaseLock(); }
      return JSON.parse(Buffer.concat(chunks).toString('utf8'));
    } catch (error) {
      if (error.unauthorized) throw error;
      throw new Error('Nao foi possivel consultar o provedor. Confira a rede, a configuracao e a permissao da API.');
    }
  }
  async refresh(id) {
    const stored = await this.read(id);
    if (!stored || !(await this.status(id)).credential_active) throw new Error('Vincule uma credencial ativa do provedor no Cofre.');
    const config = stored.config;
    return this.vault.withCredential(stored.credential_id, id, async value => {
      const credentials = JSON.parse(value);
      let token;
      const deadline = Date.now() + 120000;
      const authenticate = async () => {
        const result = await this.json(config.token_url, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json' }, body: new URLSearchParams({ grant_type: 'client_credentials', ...credentials }).toString() });
        if (typeof result?.access_token !== 'string' || result.access_token.length < 10 || result.access_token.length > 8192 || String(result.token_type || 'Bearer').toLowerCase() !== 'bearer') throw new Error('Resposta de autenticacao invalida.');
        token = result.access_token;
      };
      const records = [], ids = new Set();
      try {
        await authenticate();
        let priorTotal = null;
        for (let page = 1; page <= 500; page++) {
          if (Date.now() > deadline) throw new Error('A consulta do provedor excedeu o tempo limite. Tente novamente.');
          const url = new URL(config.clients_url); url.search = new URLSearchParams({ page, pageSize: 25 }).toString();
          let response;
          for (let attempt = 0; attempt < 2; attempt++) {
            try { response = await this.json(url.href, { headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' } }); break; }
            catch (error) { if (attempt === 0 && error.unauthorized) { await authenticate(); continue; } throw error; }
          }
          const items = Array.isArray(response) ? response : ['items', 'data', 'results', 'clients', 'value'].map(k => response?.[k]).find(Array.isArray);
          if (!Array.isArray(items) || items.length > 25) throw new Error('A lista retornada pelo provedor e invalida.');
          for (const row of items) {
            const sourceId = row?.[config.fields.id], status = row?.[config.fields.status], tax = row?.[config.fields.tax_id];
            if (!['number', 'string'].includes(typeof sourceId) || !String(sourceId) || String(sourceId).length > 200 || ids.has(String(sourceId)) || typeof status !== 'string' || (tax != null && !['string','number'].includes(typeof tax))) throw new Error('Cadastro duplicado ou invalido no provedor.');
            ids.add(String(sourceId));
            records.push({ external_id: String(sourceId), tax_id: String(tax ?? ''), active: status === config.active_value });
          }
          const containers = [response, ...['pagination', 'meta', 'data', 'paging'].map(k => response?.[k])].filter(v => v && !Array.isArray(v) && typeof v === 'object');
          const totals = containers.flatMap(c => ['totalPages','total_pages','pageCount','page_count'].filter(k => k in c).map(k => c[k]));
          if (totals.some(t => !Number.isInteger(t) || t < 1 || t > 500) || new Set(totals).size > 1) throw new Error('Paginacao do provedor invalida.');
          const total = totals[0] ?? null;
          if (priorTotal !== null && total !== priorTotal) throw new Error('A paginacao mudou durante a consulta. Tente novamente.');
          if (total !== null) priorTotal = total;
          if (total !== null && page > total) throw new Error('Paginacao do provedor invalida.');
          const more = total !== null ? page < total : items.length === 25;
          if (more && !items.length) throw new Error('A lista do provedor esta incompleta.');
          if (!more) {
            const checked = new Date();
            const result = await this.engine.request('source.eligibility.apply', { id, provider_id: config.provider_id, records, checked_at: checked.toISOString(), valid_until: new Date(+checked + 900000).toISOString(), evidence_sha256: createHash('sha256').update(JSON.stringify(records)).digest('hex') });
            return { ...result, source_records: records.length, checked_at: checked.toISOString(), valid_until: new Date(+checked + 900000).toISOString(), provider_label: config.label };
          }
        }
        throw new Error('O limite de paginas do provedor foi atingido.');
      } finally { token = undefined; credentials.client_secret = ''; }
    });
  }
}

module.exports = { EligibilityHost, validateConfig, credentialsFromEnv };
