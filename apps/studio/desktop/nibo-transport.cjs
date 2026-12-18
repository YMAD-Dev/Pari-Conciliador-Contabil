const NIBO_ORIGIN = 'https://api.nibo.com.br';
const NIBO_SCHEDULES_PATH = '/empresas/v1/schedules';
const MAX_RESPONSE_BYTES = 2 * 1024 * 1024;
const ALLOWED_QUERY_KEYS = new Set(['$orderby', '$skip', '$top']);

function validId(value) {
  return typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value);
}

async function readJsonBounded(response, maxBytes) {
  const declared = Number(response.headers?.get?.('content-length'));
  if (Number.isFinite(declared) && declared > maxBytes) throw new Error('RESPONSE_TOO_LARGE');
  if (!response.body || typeof response.body.getReader !== 'function') throw new Error('INVALID_RESPONSE');
  const reader = response.body.getReader();
  const chunks = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel();
        throw new Error('RESPONSE_TOO_LARGE');
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock?.();
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  let parsed;
  try { parsed = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch { throw new Error('INVALID_RESPONSE'); }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('INVALID_RESPONSE');
  return parsed;
}

class NiboHostTransport {
  constructor({ vault, fetchImpl = globalThis.fetch } = {}) {
    if (!vault || typeof vault.withCredential !== 'function' || typeof fetchImpl !== 'function') {
      throw new TypeError('Nibo host transport dependencies are unavailable.');
    }
    this.vault = vault;
    this.fetchImpl = fetchImpl;
  }

  async getSchedules({ instanceId, credentialId, query, timeoutSeconds = 10, maxResponseBytes = MAX_RESPONSE_BYTES }) {
    if (!validId(instanceId) || !validId(credentialId)) throw new Error('CREDENTIAL_REFERENCE_REQUIRED');
    if (!query || typeof query !== 'object' || Array.isArray(query)
        || Object.keys(query).some(key => !ALLOWED_QUERY_KEYS.has(key))
        || Object.values(query).some(value => typeof value !== 'string' || value.length > 64)) {
      throw new Error('INVALID_QUERY');
    }
    if (typeof timeoutSeconds !== 'number' || !Number.isFinite(timeoutSeconds) || timeoutSeconds <= 0 || timeoutSeconds > 60
        || !Number.isInteger(maxResponseBytes) || maxResponseBytes < 1 || maxResponseBytes > MAX_RESPONSE_BYTES) {
      throw new Error('INVALID_TRANSPORT_LIMIT');
    }
    const url = new URL(NIBO_SCHEDULES_PATH, NIBO_ORIGIN);
    for (const [key, value] of Object.entries(query)) url.searchParams.set(key, value);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutSeconds * 1000);
    try {
      return await this.vault.withCredential(credentialId, instanceId, async token => {
        if (typeof token !== 'string' || !token || token.length > 16000) throw new Error('CREDENTIAL_INVALID');
        let response;
        try {
          response = await this.fetchImpl(url, {
            method: 'GET',
            headers: { Accept: 'application/json', ApiToken: token },
            redirect: 'error',
            credentials: 'omit',
            cache: 'no-store',
            signal: controller.signal,
          });
        } catch {
          throw new Error('UPSTREAM_UNAVAILABLE');
        }
        if (!response.ok) {
          if (response.status === 401 || response.status === 403) throw new Error('UPSTREAM_AUTHORIZATION_FAILED');
          if (response.status === 429 || response.status >= 500) throw new Error('UPSTREAM_TEMPORARILY_UNAVAILABLE');
          throw new Error('UPSTREAM_REQUEST_REJECTED');
        }
        return readJsonBounded(response, maxResponseBytes);
      });
    } catch (error) {
      const allowed = new Set(['CREDENTIAL_INVALID', 'UPSTREAM_UNAVAILABLE', 'UPSTREAM_AUTHORIZATION_FAILED',
        'UPSTREAM_TEMPORARILY_UNAVAILABLE', 'UPSTREAM_REQUEST_REJECTED', 'RESPONSE_TOO_LARGE', 'INVALID_RESPONSE']);
      if (error instanceof Error && allowed.has(error.message)) throw error;
      throw new Error('CREDENTIAL_UNAVAILABLE');
    } finally {
      clearTimeout(timeout);
    }
  }
}

module.exports = { NIBO_ORIGIN, NIBO_SCHEDULES_PATH, MAX_RESPONSE_BYTES, NiboHostTransport };
