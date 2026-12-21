const http = require("node:http");
const { randomBytes, createHash, timingSafeEqual } = require("node:crypto");
const { PublicClientApplication } = require("@azure/msal-node");

const UUID = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
function validateIdentity(config) {
  if (
    !config ||
    !UUID.test(config.id) ||
    !UUID.test(config.client_id) ||
    !(
      UUID.test(config.tenant_id) ||
      ["common", "organizations", "consumers"].includes(config.tenant_id)
    ) ||
    !["onedrive", "sharepoint"].includes(config.provider) ||
    !["input", "output", "both"].includes(config.access_mode)
  )
    throw new Error("MICROSOFT_CONFIG_INVALID");
  return config;
}
function scopes(config) {
  return [
    config.provider === "sharepoint"
      ? "https://graph.microsoft.com/Sites.Selected"
      : `https://graph.microsoft.com/${config.access_mode === "input" ? "Files.Read" : "Files.ReadWrite"}`,
  ];
}
function sameState(actual, expected) {
  if (typeof actual !== "string") return false;
  const a = Buffer.from(actual),
    b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}
async function jsonBounded(response, maximum = 128 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body || []) {
    size += chunk.length;
    if (size > maximum) throw new Error("CLOUD_RESPONSE_LIMIT");
    chunks.push(Buffer.from(chunk));
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new Error("CLOUD_INVALID_RESPONSE");
  }
}
function networkClient(fetchImpl = fetch) {
  const request = async (url, options, method) => {
    const endpoint = new URL(url);
    if (
      endpoint.origin !== "https://login.microsoftonline.com" ||
      endpoint.username ||
      endpoint.password
    )
      throw new Error("MICROSOFT_ORIGIN_REJECTED");
    const response = await fetchImpl(endpoint, {
      method,
      headers: options?.headers,
      body: method === "POST" ? options?.body : undefined,
      redirect: "error",
      credentials: "omit",
      cache: "no-store",
      signal: AbortSignal.timeout(20000),
    });
    return {
      status: response.status,
      headers: Object.fromEntries(response.headers),
      body: await jsonBounded(response),
    };
  };
  return {
    sendGetRequestAsync: (url, options) => request(url, options, "GET"),
    sendPostRequestAsync: (url, options) => request(url, options, "POST"),
  };
}

class Microsoft365Auth {
  constructor({ vault, openExternal, applicationFactory, fetchImpl }) {
    this.vault = vault;
    this.openExternal = openExternal;
    this.sessions = new Map();
    this.queues = new Map();
    this.factory =
      applicationFactory || ((config) => new PublicClientApplication(config));
    this.network = networkClient(fetchImpl);
  }
  application(config) {
    validateIdentity(config);
    return this.factory({
      auth: {
        clientId: config.client_id,
        authority: `https://login.microsoftonline.com/${config.tenant_id}`,
      },
      system: {
        networkClient: this.network,
        loggerOptions: { piiLoggingEnabled: false, loggerCallback: () => {} },
      },
    });
  }
  async reference(config) {
    return (await this.vault.list()).findLast(
      (r) =>
        r.instance_id === config.id &&
        r.purpose === "microsoft365-cache" &&
        !r.revoked,
    );
  }
  async status(config) {
    validateIdentity(config);
    const session = this.sessions.get(config.id);
    if (session && ["waiting", "connecting", "error"].includes(session.status))
      return { status: session.status, message: session.message };
    return (await this.reference(config))
      ? {
          status: "connected",
          message:
            "Conta autorizada. O acesso será confirmado ao consultar a pasta.",
        }
      : {
          status: "disconnected",
          message: "Entre na Microsoft para autorizar este aplicativo.",
        };
  }
  async start(config) {
    validateIdentity(config);
    if (
      ["waiting", "connecting"].includes(this.sessions.get(config.id)?.status)
    )
      return this.status(config);
    const state = {
      status: "connecting",
      message: "Preparando a autorização Microsoft...",
    };
    this.sessions.set(config.id, state);
    state.task = this.signIn(config, state)
      .catch(() => {
        if (this.sessions.get(config.id) === state) {
          state.status = "error";
          state.message =
            "Não foi possível autorizar. Confira o registro do Pari, o consentimento e tente novamente.";
        }
      })
      .finally(() => {
        clearTimeout(state.timer);
        state.server?.close();
      });
    return this.status(config);
  }
  async signIn(config, session) {
    const application = this.application(config);
    const state = randomBytes(32).toString("base64url"),
      verifier = randomBytes(48).toString("base64url");
    const challenge = createHash("sha256").update(verifier).digest("base64url");
    let resolveCode, rejectCode;
    const codePromise = new Promise((resolve, reject) => {
      resolveCode = resolve;
      rejectCode = reject;
    });
    codePromise.catch(() => {});
    session.cancel = () => rejectCode(new Error("MICROSOFT_CANCELLED"));
    session.server = http.createServer((req, res) => {
      res.setHeader("Cache-Control", "no-store");
      res.setHeader(
        "Content-Security-Policy",
        "default-src 'none'; frame-ancestors 'none'",
      );
      let url;
      try {
        url = new URL(req.url, "http://localhost");
      } catch {
        res.writeHead(400);
        res.end();
        return;
      }
      if (
        req.method !== "GET" ||
        url.pathname !== "/callback" ||
        !sameState(url.searchParams.get("state"), state)
      ) {
        res.writeHead(400);
        res.end("Solicitação inválida. Volte ao Pari.");
        return;
      }
      const code = url.searchParams.get("code");
      if (url.searchParams.has("error") || !code || code.length > 16000) {
        res.end("Acesso não autorizado. Volte ao Pari.");
        rejectCode(new Error("MICROSOFT_DENIED"));
        return;
      }
      res.end("Autorização recebida. Volte ao Pari.");
      resolveCode(code);
      session.server.close();
    });
    await new Promise((resolve, reject) => {
      session.server.once("error", reject);
      session.server.listen(0, "localhost", resolve);
    });
    session.timer = setTimeout(
      () => rejectCode(new Error("MICROSOFT_TIMEOUT")),
      180000,
    );
    const redirectUri = `http://localhost:${session.server.address().port}/callback`;
    const url = await application.getAuthCodeUrl({
      scopes: scopes(config),
      redirectUri,
      state,
      codeChallenge: challenge,
      codeChallengeMethod: "S256",
      prompt: "select_account",
    });
    if (new URL(url).origin !== "https://login.microsoftonline.com")
      throw new Error("MICROSOFT_ORIGIN_REJECTED");
    session.status = "waiting";
    session.message = "Conclua a entrada e o consentimento no navegador.";
    await this.openExternal(url);
    const code = await codePromise;
    const result = await application.acquireTokenByCode({
      code,
      scopes: scopes(config),
      redirectUri,
      codeVerifier: verifier,
    });
    if (
      this.sessions.get(config.id) !== session ||
      !result?.account?.homeAccountId
    )
      throw new Error("MICROSOFT_CANCELLED");
    const previous = await this.reference(config);
    const saved = await this.vault.store({
      label: "Microsoft 365 · Pari",
      instance_id: config.id,
      purpose: "microsoft365-cache",
      value: JSON.stringify({
        client_id: config.client_id,
        tenant_id: config.tenant_id,
        account_id: result.account.homeAccountId,
        cache: application.getTokenCache().serialize(),
      }),
    });
    if (this.sessions.get(config.id) !== session) {
      await this.vault.revoke(saved.id);
      throw new Error("MICROSOFT_CANCELLED");
    }
    if (previous) await this.vault.revoke(previous.id);
    session.status = "connected";
    session.message = "Conta autorizada. Selecione a biblioteca e a pasta.";
  }
  async withToken(config, action) {
    validateIdentity(config);
    const previous = this.queues.get(config.id) || Promise.resolve();
    const operation = previous.then(async () => {
      const reference = await this.reference(config);
      if (!reference) throw new Error("MICROSOFT_SIGN_IN_REQUIRED");
      const bundle = await this.vault.withCredential(
        reference.id,
        config.id,
        (raw) => JSON.parse(raw),
      );
      if (
        bundle.client_id !== config.client_id ||
        bundle.tenant_id !== config.tenant_id ||
        (config.account_id && config.account_id !== bundle.account_id)
      )
        throw new Error("MICROSOFT_ACCOUNT_CHANGED");
      const app = this.application(config);
      app.getTokenCache().deserialize(bundle.cache);
      const account = await app
        .getTokenCache()
        .getAccountByHomeId(bundle.account_id);
      if (!account) throw new Error("MICROSOFT_SIGN_IN_REQUIRED");
      let result;
      try {
        result = await app.acquireTokenSilent({
          account,
          scopes: scopes(config),
        });
      } catch {
        throw new Error("MICROSOFT_SIGN_IN_REQUIRED");
      }
      if (typeof result?.accessToken !== "string" || !result.accessToken)
        throw new Error("MICROSOFT_SIGN_IN_REQUIRED");
      await this.vault.replaceCache(
        reference.id,
        config.id,
        JSON.stringify({ ...bundle, cache: app.getTokenCache().serialize() }),
      );
      if (
        !(await this.vault.list()).some(
          (r) => r.id === reference.id && !r.revoked,
        )
      )
        throw new Error("MICROSOFT_SIGN_IN_REQUIRED");
      return { token: result.accessToken, account: bundle.account_id };
    });
    const tail = operation.catch(() => {});
    this.queues.set(config.id, tail);
    try {
      const session = await operation;
      return await action(session.token, session.account);
    } catch (error) {
      if (error?.message === "MICROSOFT_SIGN_IN_REQUIRED")
        this.sessions.set(config.id, {
          status: "error",
          message:
            "A autorização precisa ser renovada. Entre novamente na Microsoft.",
        });
      throw error;
    } finally {
      if (this.queues.get(config.id) === tail) this.queues.delete(config.id);
    }
  }
  async disconnect(config) {
    const session = this.sessions.get(config.id);
    this.sessions.delete(config.id);
    session?.cancel?.();
    session?.server?.close();
    clearTimeout(session?.timer);
    await this.vault.revokeInstance(config.id);
    return { disconnected: true };
  }
  close() {
    for (const s of this.sessions.values()) {
      s.cancel?.();
      clearTimeout(s.timer);
      s.server?.close();
    }
    this.sessions.clear();
  }
}
module.exports = {
  Microsoft365Auth,
  validateIdentity,
  scopes,
  sameState,
  jsonBounded,
  networkClient,
};
