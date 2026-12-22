const fs = require("node:fs/promises");
const path = require("node:path");
const { randomUUID, createHash } = require("node:crypto");
const {
  Microsoft365Auth,
  validateIdentity,
  jsonBounded,
} = require("./microsoft365-auth.cjs");

const GRAPH = "https://graph.microsoft.com";
const MAX_BYTES = 64 * 1024 * 1024;
const UUID = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const identifier = (value) => {
  if (
    typeof value !== "string" ||
    !value ||
    value.length > 1024 ||
    /[\x00-\x20/\\?#%]/.test(value)
  )
    throw Error("CLOUD_INVALID_RESOURCE");
  return encodeURIComponent(value);
};
const allowedFile = (name) =>
  typeof name === "string" &&
  !name.startsWith(".") &&
  !/[\x00-\x1f/\\:]/.test(name) &&
  /\.(pdf|xml|csv|txt|json|xlsx|xls|docx|ods|png|jpe?g|tiff?)$/i.test(name);
const exact = (value, keys) =>
  value &&
  typeof value === "object" &&
  !Array.isArray(value) &&
  Object.keys(value).sort().join("|") === [...keys].sort().join("|");
function remoteError(status) {
  return Error(
    status === 401
      ? "MICROSOFT_SIGN_IN_REQUIRED"
      : status === 403
        ? "CLOUD_PERMISSION_REQUIRED"
        : status === 404
          ? "CLOUD_RESOURCE_UNAVAILABLE"
          : status === 409
            ? "OUTPUT_DESTINATION_CONFLICT"
            : status === 412
              ? "REPOSITORY_SOURCE_CHANGED"
              : status === 429 || status >= 500
                ? "CLOUD_RETRY_LATER"
                : "CLOUD_REQUEST_REJECTED",
  );
}
async function bytesBounded(response, maximum = MAX_BYTES) {
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body || []) {
    size += chunk.length;
    if (size > maximum) throw Error("CLOUD_DOCUMENT_LIMIT");
    chunks.push(Buffer.from(chunk));
  }
  return Buffer.concat(chunks);
}

class Microsoft365Repositories {
  constructor({ directory, vault, openExternal, fetchImpl = fetch, auth }) {
    this.directory = directory;
    this.file = path.join(directory, "microsoft365-repositories.json");
    this.vault = vault;
    this.fetch = fetchImpl;
    this.auth =
      auth || new Microsoft365Auth({ vault, openExternal, fetchImpl });
    this.choices = new Map();
    this.mutations = Promise.resolve();
  }
  async read() {
    try {
      const info = await fs.lstat(this.file);
      if (!info.isFile() || info.isSymbolicLink() || info.size > 1024 * 1024)
        throw Error();
      const data = JSON.parse(await fs.readFile(this.file, "utf8"));
      if (data.version !== 1 || !Array.isArray(data.connections)) throw Error();
      return data;
    } catch (error) {
      if (error.code === "ENOENT") return { version: 1, connections: [] };
      throw Error("CLOUD_CONFIGURATION_UNAVAILABLE");
    }
  }
  async mutate(action) {
    const task = this.mutations.then(async () => {
      const data = await this.read();
      const result = await action(data);
      await fs.mkdir(this.directory, { recursive: true });
      const temporary = this.file + "." + randomUUID() + ".tmp";
      await fs.writeFile(temporary, JSON.stringify(data), {
        flag: "wx",
        mode: 0o600,
      });
      await fs.rename(temporary, this.file);
      return result;
    });
    this.mutations = task.catch(() => {});
    return task;
  }
  async configuration(id) {
    if (!UUID.test(id)) throw Error("CLOUD_INVALID_RESOURCE");
    const found = (await this.read()).connections.find(
      (c) => c.id === id && c.enabled,
    );
    if (!found) throw Error("CLOUD_NOT_CONFIGURED");
    return validateIdentity(found);
  }
  async list() {
    const data = await this.read();
    return {
      connections: await Promise.all(
        data.connections
          .filter((c) => c.enabled)
          .map(async (c) => ({
            id: c.id,
            label: c.label,
            provider: c.provider,
            access_mode: c.access_mode,
            bound: !!c.root_item_id,
            client_id: c.client_id,
            tenant_id: c.tenant_id,
            ...(await this.auth.status(c)),
          })),
      ),
    };
  }
  async create(payload) {
    if (
      !exact(payload, [
        "label",
        "client_id",
        "tenant_id",
        "provider",
        "access_mode",
        "site_url",
      ]) ||
      typeof payload.label !== "string" ||
      !payload.label.trim() ||
      payload.label.length > 80 ||
      /[\x00-\x1f]/.test(payload.label)
    )
      throw Error("MICROSOFT_CONFIG_INVALID");
    const config = validateIdentity({
      ...payload,
      id: randomUUID(),
      enabled: true,
    });
    if (config.provider === "sharepoint") {
      let site;
      try {
        site = new URL(config.site_url);
      } catch {
        throw Error("CLOUD_SITE_INVALID");
      }
      if (
        site.protocol !== "https:" ||
        site.port ||
        site.username ||
        site.password ||
        !site.hostname.endsWith(".sharepoint.com") ||
        site.search ||
        site.hash ||
        !/^\/(?:(?:sites|teams)\/[A-Za-z0-9_.% -]+\/?)?$/.test(site.pathname)
      )
        throw Error("CLOUD_SITE_INVALID");
      config.site_url = site.href;
    } else if (config.site_url !== "") throw Error("MICROSOFT_CONFIG_INVALID");
    await this.mutate((data) => {
      if (data.connections.length >= 50) throw Error("CLOUD_CONNECTION_LIMIT");
      data.connections.push(config);
    });
    return { id: config.id };
  }
  async request(
    token,
    resource,
    { method = "GET", body, headers = {}, raw = false } = {},
  ) {
    const endpoint = new URL(resource, GRAPH);
    if (
      endpoint.origin !== GRAPH ||
      !endpoint.pathname.startsWith("/v1.0/") ||
      endpoint.username ||
      endpoint.password
    )
      throw Error("CLOUD_ORIGIN_REJECTED");
    let response;
    try {
      response = await this.fetch(endpoint, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/json",
          ...(body && !Buffer.isBuffer(body)
            ? { "Content-Type": "application/json" }
            : {}),
          ...headers,
        },
        body:
          body === undefined
            ? undefined
            : Buffer.isBuffer(body)
              ? body
              : JSON.stringify(body),
        redirect: "manual",
        credentials: "omit",
        cache: "no-store",
        signal: AbortSignal.timeout(20000),
      });
    } catch {
      throw Error("CLOUD_UNAVAILABLE");
    }
    if (raw && [200, 302, 303, 307].includes(response.status)) return response;
    if (!response.ok) throw remoteError(response.status);
    return jsonBounded(response, 192 * 1024);
  }
  itemPath(drive, item) {
    return `/v1.0/drives/${identifier(drive)}/items/${identifier(item)}`;
  }
  async within(config, token, item) {
    let current = await this.request(
      token,
      this.itemPath(config.drive_id, item),
    );
    const original = current;
    const seen = new Set();
    for (let depth = 0; depth < 64; depth++) {
      if (config.deadline && Date.now() > config.deadline)
        throw Error("CLOUD_RETRY_LATER");
      if (
        current.remoteItem ||
        (current.parentReference?.driveId &&
          current.parentReference.driveId !== config.drive_id)
      )
        throw Error("CLOUD_SCOPE_REJECTED");
      if (current.id === config.root_item_id) return original;
      if (seen.has(current.id) || !current.parentReference?.id)
        throw Error("CLOUD_SCOPE_REJECTED");
      seen.add(current.id);
      current = await this.request(
        token,
        this.itemPath(config.drive_id, current.parentReference.id),
      );
    }
    throw Error("CLOUD_SCOPE_REJECTED");
  }
  async roots(id) {
    const config = await this.configuration(id);
    return this.auth.withToken(config, async (token) => {
      let drives;
      if (config.provider === "onedrive") {
        const drive = await this.request(
          token,
          "/v1.0/me/drive?$select=id,name,driveType",
        );
        drives = [drive];
      } else {
        const site = new URL(config.site_url);
        const resource =
          site.pathname === "/"
            ? `/v1.0/sites/${site.hostname}:/`
            : `/v1.0/sites/${site.hostname}:${site.pathname.replace(/\/$/, "")}`;
        const resolved = await this.request(token, resource + "?$select=id");
        const response = await this.request(
          token,
          `/v1.0/sites/${identifier(resolved.id)}/drives?$select=id,name,driveType`,
        );
        drives = response.value;
      }
      if (!Array.isArray(drives) || drives.length > 100)
        throw Error("CLOUD_INVALID_RESPONSE");
      const choices = [];
      for (const drive of drives) {
        identifier(drive.id);
        const root = await this.request(
          token,
          `/v1.0/drives/${identifier(drive.id)}/root?$select=id,name,folder`,
        );
        if (!root.folder) continue;
        choices.push({
          drive_id: drive.id,
          id: root.id,
          name: drive.name || root.name || "Documentos",
        });
      }
      this.choices.set(id, new Set(choices.map((c) => c.drive_id)));
      return { folders: choices };
    });
  }
  async chooseFolders(id, drive, folder, cursor) {
    const config = await this.configuration(id);
    if (config.root_item_id || !this.choices.get(id)?.has(drive))
      throw Error("CLOUD_SCOPE_REJECTED");
    return this.auth.withToken(config, async (token) => {
      const base = this.itemPath(drive, folder);
      const item = await this.request(token, base);
      if (!item.folder || item.remoteItem) throw Error("CLOUD_FOLDER_REQUIRED");
      const resource = this.cursor(cursor, base + "/children");
      const response = await this.request(token, resource);
      return {
        folders: (response.value || [])
          .filter((i) => i.folder && !i.remoteItem)
          .map((i) => ({ drive_id: drive, id: i.id, name: i.name })),
        next_cursor: response["@odata.nextLink"] || null,
      };
    });
  }
  cursor(cursor, base) {
    if (!cursor)
      return (
        base +
        "?$top=100&$select=id,name,size,eTag,folder,file,parentReference,remoteItem"
      );
    if (typeof cursor !== "string" || cursor.length > 16000)
      throw Error("CLOUD_CURSOR_REJECTED");
    const url = new URL(cursor, GRAPH);
    if (
      url.origin !== GRAPH ||
      url.pathname !== base ||
      url.username ||
      url.password ||
      url.hash ||
      [...url.searchParams.keys()].some(
        (k) =>
          !["$top", "$select", "$skiptoken", "$skipToken", "$orderby"].includes(
            k,
          ),
      )
    )
      throw Error("CLOUD_CURSOR_REJECTED");
    return url.href;
  }
  async bind(id, drive, folder) {
    const config = await this.configuration(id);
    if (config.root_item_id || !this.choices.get(id)?.has(drive))
      throw Error("CLOUD_SCOPE_REJECTED");
    return this.auth.withToken(config, async (token, account) => {
      const item = await this.request(token, this.itemPath(drive, folder));
      if (!item.folder || item.remoteItem) throw Error("CLOUD_FOLDER_REQUIRED");
      await this.mutate((data) => {
        const current = data.connections.find((c) => c.id === id && c.enabled);
        if (!current || current.root_item_id)
          throw Error("CLOUD_SCOPE_REJECTED");
        Object.assign(current, {
          drive_id: drive,
          root_item_id: item.id,
          root_name: item.name,
          account_id: account,
        });
      });
      return {
        id,
        label: config.label,
        provider: "microsoft365",
        service: config.provider,
        access_mode: config.access_mode,
      };
    });
  }
  async browse(config, token, payload) {
    if (!["input", "both"].includes(config.access_mode))
      throw Error("REPOSITORY_INPUT_NOT_AUTHORIZED");
    const folder = payload.folder_id || config.root_item_id;
    const item = await this.within(config, token, folder);
    if (!item.folder) throw Error("CLOUD_FOLDER_REQUIRED");
    const response = await this.request(
      token,
      this.cursor(
        payload.cursor,
        this.itemPath(config.drive_id, folder) + "/children",
      ),
    );
    if (!Array.isArray(response.value) || response.value.length > 200)
      throw Error("CLOUD_INVALID_RESPONSE");
    const folders = [],
      resources = [];
    for (const row of response.value) {
      if (row.remoteItem) continue;
      if (row.folder) folders.push({ id: row.id, name: row.name });
      else if (
        row.file &&
        allowedFile(row.name) &&
        Number.isSafeInteger(row.size) &&
        row.size >= 0 &&
        row.size <= MAX_BYTES &&
        typeof row.eTag === "string"
      )
        resources.push({
          repository_id: config.id,
          resource_id: row.id,
          name: row.name,
          size: row.size,
          version: hash(row.eTag),
          etag: hash(row.eTag),
        });
    }
    return {
      folder_id: folder === config.root_item_id ? "" : folder,
      parent_id:
        folder === config.root_item_id
          ? null
          : item.parentReference?.id === config.root_item_id
            ? ""
            : item.parentReference?.id,
      folders,
      resources,
      next_cursor: response["@odata.nextLink"] || null,
      source_content_read: false,
    };
  }
  async downloadBytes(config, token, item, expected) {
    const before = await this.within(config, token, item);
    if (
      !before.file ||
      !allowedFile(before.name) ||
      !Number.isSafeInteger(before.size) ||
      before.size < 0 ||
      before.size > MAX_BYTES
    )
      throw Error("CLOUD_DOCUMENT_LIMIT");
    if (hash(before.eTag || "") !== expected)
      throw Error("REPOSITORY_SOURCE_CHANGED");
    let response = await this.request(
      token,
      this.itemPath(config.drive_id, item) + "/content",
      { raw: true },
    );
    if (response.status !== 200) {
      let location;
      try {
        location = new URL(response.headers.get("location"));
      } catch {
        throw Error("CLOUD_DOWNLOAD_REJECTED");
      }
      if (
        location.protocol !== "https:" ||
        location.port ||
        location.username ||
        location.password ||
        ![".sharepoint.com", ".sharepointonline.com", ".1drv.com"].some((s) =>
          location.hostname.endsWith(s),
        )
      )
        throw Error("CLOUD_DOWNLOAD_REJECTED");
      // Preauthenticated download URL: never forward the Graph bearer token.
      response = await this.fetch(location, {
        method: "GET",
        redirect: "error",
        credentials: "omit",
        cache: "no-store",
        signal: AbortSignal.timeout(30000),
      });
      if (!response.ok) throw Error("CLOUD_DOWNLOAD_UNAVAILABLE");
    }
    const bytes = await bytesBounded(response);
    const after = await this.request(
      token,
      this.itemPath(config.drive_id, item),
    );
    if (before.eTag !== after.eTag || bytes.length !== before.size)
      throw Error("REPOSITORY_SOURCE_CHANGED");
    return bytes;
  }
  async download(config, token, payload) {
    if (!["input", "both"].includes(config.access_mode))
      throw Error("REPOSITORY_INPUT_NOT_AUTHORIZED");
    const bytes = await this.downloadBytes(
      config,
      token,
      payload.resource_id,
      payload.source_version,
    );
    const fileId = randomUUID();
    const incoming = path.join(this.directory, "CloudIncoming");
    await fs.mkdir(incoming, { recursive: true });
    await fs.writeFile(path.join(incoming, fileId + ".blob"), bytes, {
      flag: "wx",
      mode: 0o600,
    });
    return {
      file_id: fileId,
      size: bytes.length,
      sha256: hash(bytes),
      source_version: payload.source_version,
    };
  }
  async repository(payload) {
    if (!payload || typeof payload !== "object" || !UUID.test(payload.id))
      throw Error("CLOUD_INVALID_REQUEST");
    const config = {
      ...(await this.configuration(payload.id)),
      deadline: Date.now() + (payload.verb === "deliver" ? 540000 : 90000),
    };
    if (!config.root_item_id) throw Error("CLOUD_FOLDER_REQUIRED");
    return this.auth.withToken(config, async (token) => {
      if (payload.verb === "health" && exact(payload, ["id", "verb"])) {
        const root = await this.within(config, token, config.root_item_id);
        if (!root.folder) throw Error("CLOUD_FOLDER_REQUIRED");
        return { status: "available", code: "CLOUD_FOLDER_AVAILABLE" };
      }
      if (
        payload.verb === "browse" &&
        exact(payload, ["id", "verb", "folder_id", "cursor"])
      )
        return this.browse(config, token, payload);
      if (payload.verb === "delta" && exact(payload, ["id", "verb", "cursor"]))
        return this.delta(config, token, payload.cursor);
      if (
        payload.verb === "download" &&
        exact(payload, ["id", "verb", "resource_id", "source_version"])
      )
        return this.download(config, token, payload);
      if (payload.verb === "deliver")
        return this.deliver(config, token, payload);
      if (
        payload.verb === "verify" &&
        exact(payload, ["id", "verb", "receipt"])
      )
        return { verified: await this.verify(config, token, payload.receipt) };
      throw Error("CLOUD_INVALID_REQUEST");
    });
  }
  async delta(config, token, cursor) {
    if (!["input", "both"].includes(config.access_mode))
      throw Error("REPOSITORY_INPUT_NOT_AUTHORIZED");
    await this.within(config, token, config.root_item_id);
    const base = this.itemPath(config.drive_id, config.root_item_id) + "/delta";
    let resource =
      base +
      "?$top=100&$select=id,name,size,eTag,folder,file,parentReference,remoteItem,deleted";
    if (cursor) {
      if (typeof cursor !== "string" || cursor.length > 16000)
        throw Error("CLOUD_CURSOR_REJECTED");
      const endpoint = new URL(cursor, GRAPH);
      const ownRoot = `/v1.0/drives/${identifier(config.drive_id)}/root/delta`;
      if (
        endpoint.origin !== GRAPH ||
        endpoint.username ||
        endpoint.password ||
        endpoint.hash ||
        [...endpoint.searchParams.keys()].some(
          (k) =>
            ![
              "token",
              "$deltatoken",
              "$skiptoken",
              "$skipToken",
              "$top",
              "$select",
            ].includes(k),
        )
      )
        throw Error("CLOUD_CURSOR_REJECTED");
      if (endpoint.pathname !== base) {
        const root = await this.request(
          token,
          `/v1.0/drives/${identifier(config.drive_id)}/root?$select=id`,
        );
        if (endpoint.pathname !== ownRoot || root.id !== config.root_item_id)
          throw Error("CLOUD_CURSOR_REJECTED");
      }
      resource = endpoint.href;
    }
    let response;
    try {
      response = await this.request(token, resource);
    } catch (error) {
      if (error.message === "CLOUD_REQUEST_REJECTED")
        return {
          supported: false,
          reason: "SELECTED_FOLDER_DELTA_UNAVAILABLE",
        };
      throw error;
    }
    if (!Array.isArray(response.value) || response.value.length > 200)
      throw Error("CLOUD_INVALID_RESPONSE");
    const resources = [],
      deleted = [];
    for (const row of response.value) {
      identifier(row.id);
      if (row.deleted) {
        deleted.push(row.id);
        continue;
      }
      if (!row.file) continue;
      let item;
      try {
        item = await this.within(config, token, row.id);
      } catch (error) {
        if (
          ["CLOUD_SCOPE_REJECTED", "CLOUD_RESOURCE_UNAVAILABLE"].includes(
            error.message,
          )
        ) {
          deleted.push(row.id);
          continue;
        }
        throw error;
      }
      if (item.remoteItem || !allowedFile(item.name)) continue;
      if (
        !Number.isSafeInteger(item.size) ||
        item.size < 0 ||
        typeof item.eTag !== "string"
      )
        throw Error("CLOUD_INVALID_RESPONSE");
      resources.push({
        resource_id: item.id,
        parent_id: item.parentReference?.id || "",
        name: item.name,
        size: item.size,
        version: hash(item.eTag),
      });
    }
    return {
      supported: true,
      resources,
      deleted_ids: deleted,
      next_cursor: response["@odata.nextLink"] || null,
      delta_cursor: response["@odata.deltaLink"] || null,
      source_content_read: false,
    };
  }
  async transferState(config, key) {
    const label = "Microsoft 365 envio " + key.slice(0, 24);
    const history = path.join(
      this.directory,
      "CloudTransferHistory",
      config.id,
      key + ".json",
    );
    try {
      const info = await fs.lstat(history);
      if (!info.isFile() || info.isSymbolicLink() || info.size > 128 * 1024)
        throw Error("OUTPUT_TRANSFER_HISTORY_INVALID");
      const state = JSON.parse(await fs.readFile(history, "utf8"));
      if (state.key !== key) throw Error("OUTPUT_TRANSFER_HISTORY_INVALID");
      return {
        state: { ...state, sessions: {} },
        reference: null,
        label,
        completed: true,
      };
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    const reference = (await this.vault.list()).findLast(
      (r) =>
        r.instance_id === config.id &&
        r.purpose === "microsoft365-transfer" &&
        r.label === label &&
        !r.revoked,
    );
    const state = reference
      ? await this.vault.withCredential(reference.id, config.id, (raw) =>
          JSON.parse(raw),
        )
      : { key, folder_id: null, folders: {}, sessions: {} };
    if (state.key !== key) throw Error("OUTPUT_DESTINATION_CONFLICT");
    return { state, reference, label };
  }
  async saveTransfer(config, transfer) {
    const value = JSON.stringify(transfer.state);
    if (transfer.reference)
      await this.vault.replaceCache(
        transfer.reference.id,
        config.id,
        value,
        "microsoft365-transfer",
      );
    else
      transfer.reference = await this.vault.store({
        label: transfer.label,
        instance_id: config.id,
        purpose: "microsoft365-transfer",
        value,
      });
  }
  async childByName(config, token, parent, name) {
    try {
      return await this.request(
        token,
        this.itemPath(config.drive_id, parent) +
          ":/" +
          encodeURIComponent(name),
      );
    } catch (error) {
      if (error.message === "CLOUD_RESOURCE_UNAVAILABLE") return null;
      throw error;
    }
  }
  async createFolder(config, token, parent, name) {
    return this.request(
      token,
      this.itemPath(config.drive_id, parent) + "/children",
      {
        method: "POST",
        body: { name, folder: {}, "@microsoft.graph.conflictBehavior": "fail" },
      },
    );
  }
  uploadUrl(value) {
    const url = new URL(value);
    if (
      url.protocol !== "https:" ||
      url.port ||
      url.username ||
      url.password ||
      ![".sharepoint.com", ".sharepointonline.com", ".1drv.com"].some((s) =>
        url.hostname.endsWith(s),
      )
    )
      throw Error("CLOUD_UPLOAD_ORIGIN_REJECTED");
    return url;
  }
  async upload(config, token, transfer, parent, name, relative, bytes) {
    const existing = await this.childByName(config, token, parent, name);
    if (existing) {
      if (
        !existing.file ||
        existing.size !== bytes.length ||
        typeof existing.eTag !== "string"
      )
        throw Error("OUTPUT_DESTINATION_CONFLICT");
      const downloaded = await this.downloadBytes(
        config,
        token,
        existing.id,
        hash(existing.eTag),
      );
      if (hash(downloaded) !== hash(bytes))
        throw Error("OUTPUT_DESTINATION_CONFLICT");
      delete transfer.state.sessions[relative];
      await this.saveTransfer(config, transfer);
      return existing;
    }
    if (Date.now() > config.deadline) throw Error("CLOUD_RETRY_LATER");
    if (bytes.length === 0)
      return this.request(
        token,
        this.itemPath(config.drive_id, parent) +
          ":/" +
          encodeURIComponent(name) +
          ":/content?@microsoft.graph.conflictBehavior=fail",
        {
          method: "PUT",
          body: bytes,
          headers: {
            "Content-Type": "application/octet-stream",
            "If-None-Match": "*",
          },
        },
      );
    let session = transfer.state.sessions[relative];
    if (!session || Date.parse(session.expiration) <= Date.now()) {
      const created = await this.request(
        token,
        this.itemPath(config.drive_id, parent) +
          ":/" +
          encodeURIComponent(name) +
          ":/createUploadSession",
        {
          method: "POST",
          body: { item: { "@microsoft.graph.conflictBehavior": "fail" } },
        },
      );
      this.uploadUrl(created.uploadUrl);
      session = {
        url: created.uploadUrl,
        expiration: created.expirationDateTime,
      };
      transfer.state.sessions[relative] = session;
      await this.saveTransfer(config, transfer);
    }
    let offset = 0;
    const progress = await this.fetch(this.uploadUrl(session.url), {
      method: "GET",
      redirect: "error",
      credentials: "omit",
      signal: AbortSignal.timeout(20000),
    });
    if (progress.status === 404 || progress.status === 410) {
      delete transfer.state.sessions[relative];
      await this.saveTransfer(config, transfer);
      throw Error("CLOUD_RETRY_LATER");
    }
    if (!progress.ok) throw remoteError(progress.status);
    const status = await jsonBounded(progress);
    const first = status.nextExpectedRanges?.[0];
    if (typeof first !== "string" || !/^\d+-\d*$/.test(first))
      throw Error("CLOUD_UPLOAD_RESPONSE_INVALID");
    offset = Number(first.split("-")[0]);
    if (!Number.isSafeInteger(offset) || offset < 0 || offset > bytes.length)
      throw Error("CLOUD_UPLOAD_RESPONSE_INVALID");
    // Graph upload sessions require non-final ranges to be multiples of 320 KiB.
    while (offset < bytes.length || bytes.length === 0) {
      if (Date.now() > config.deadline) throw Error("CLOUD_RETRY_LATER");
      const end = Math.min(offset + 10 * 320 * 1024, bytes.length);
      const response = await this.fetch(this.uploadUrl(session.url), {
        method: "PUT",
        headers: {
          "Content-Length": String(end - offset),
          "Content-Range": bytes.length
            ? `bytes ${offset}-${end - 1}/${bytes.length}`
            : "bytes */0",
        },
        body: bytes.subarray(offset, end),
        redirect: "error",
        credentials: "omit",
        signal: AbortSignal.timeout(20000),
      });
      if (!response.ok) throw remoteError(response.status);
      const result = await jsonBounded(response);
      if ([200, 201].includes(response.status)) {
        delete transfer.state.sessions[relative];
        await this.saveTransfer(config, transfer);
        return result;
      }
      if (response.status !== 202 || !Array.isArray(result.nextExpectedRanges))
        throw Error("CLOUD_UPLOAD_RESPONSE_INVALID");
      const next = Number(String(result.nextExpectedRanges[0]).split("-")[0]);
      if (!Number.isSafeInteger(next) || next <= offset || next > bytes.length)
        throw Error("CLOUD_UPLOAD_RESPONSE_INVALID");
      offset = next;
    }
    throw Error("CLOUD_UPLOAD_RESPONSE_INVALID");
  }
  async deliver(config, token, payload) {
    if (
      !exact(payload, [
        "id",
        "verb",
        "package_reference",
        "idempotency_key",
        "inventory",
        "expected_version",
      ]) ||
      !UUID.test(payload.package_reference) ||
      typeof payload.idempotency_key !== "string" ||
      !/^[a-f0-9]{64}$/.test(payload.idempotency_key) ||
      !Array.isArray(payload.inventory) ||
      !payload.inventory.length ||
      payload.inventory.length > 100
    )
      throw Error("CLOUD_INVALID_REQUEST");
    if (!["output", "both"].includes(config.access_mode))
      throw Error("OUTPUT_DESTINATION_NOT_AUTHORIZED");
    const snapshot = path.join(
      this.directory,
      "OutputPackages",
      payload.package_reference,
    );
    if ((await fs.lstat(snapshot)).isSymbolicLink())
      throw Error("OUTPUT_INVALID_PACKAGE");
    const files = new Map();
    let total = 0;
    const seen = new Set();
    for (const item of payload.inventory) {
      if (
        !exact(item, ["path", "bytes", "sha256"]) ||
        typeof item.path !== "string" ||
        item.path.length > 240 ||
        item.path
          .split("/")
          .some(
            (p) =>
              !p ||
              p === "." ||
              p === ".." ||
              p.startsWith(".") ||
              /[\\:\x00-\x1f]/.test(p),
          ) ||
        !allowedFile(item.path.split("/").at(-1)) ||
        !Number.isSafeInteger(item.bytes) ||
        item.bytes < 0 ||
        !/^[a-f0-9]{64}$/.test(item.sha256)
      )
        throw Error("OUTPUT_INVALID_PACKAGE");
      const normalized = item.path.normalize("NFC").toLowerCase();
      if (seen.has(normalized)) throw Error("OUTPUT_INVALID_PACKAGE");
      seen.add(normalized);
      if (normalized === "pari-delivery.json")
        throw Error("OUTPUT_INVALID_PACKAGE");
      total += item.bytes;
      if (total > MAX_BYTES) throw Error("CLOUD_DOCUMENT_LIMIT");
      let target = snapshot;
      for (const part of item.path.split("/")) {
        target = path.join(target, part);
        const stat = await fs.lstat(target);
        if (stat.isSymbolicLink()) throw Error("OUTPUT_INVALID_PACKAGE");
      }
      const handle = await fs.open(target, "r");
      let bytes;
      try {
        const stat = await handle.stat();
        if (!stat.isFile() || stat.size !== item.bytes)
          throw Error("OUTPUT_PACKAGE_CHANGED");
        bytes = Buffer.alloc(item.bytes);
        let offset = 0;
        while (offset < bytes.length) {
          const read = await handle.read(
            bytes,
            offset,
            bytes.length - offset,
            offset,
          );
          if (!read.bytesRead) throw Error("OUTPUT_PACKAGE_CHANGED");
          offset += read.bytesRead;
        }
      } finally {
        await handle.close();
      }
      if (hash(bytes) !== item.sha256) throw Error("OUTPUT_PACKAGE_CHANGED");
      files.set(item.path, bytes);
    }
    await this.within(config, token, config.root_item_id);
    const digest = hash(JSON.stringify(payload.inventory));
    if (
      payload.expected_version !== null &&
      payload.expected_version !== digest
    )
      throw Error("OUTPUT_VERSION_CONFLICT");
    const transfer = await this.transferState(config, payload.idempotency_key);
    if (
      transfer.state.inventory_hash &&
      transfer.state.inventory_hash !== digest
    )
      throw Error("OUTPUT_DESTINATION_CONFLICT");
    transfer.state.inventory_hash = digest;
    if (transfer.completed) {
      const receipt = {
        destination_id: config.id,
        resource_id: transfer.state.folder_id,
        version: digest,
        sha256: digest,
        verified: true,
      };
      if (!(await this.verify(config, token, receipt)))
        throw Error("OUTPUT_DESTINATION_CONFLICT");
      return { receipt };
    }
    if (!transfer.state.folder_id) {
      const folder = await this.createFolder(
        config,
        token,
        config.root_item_id,
        "pari-" + payload.idempotency_key.slice(0, 32),
      );
      transfer.state.folder_id = folder.id;
      await this.saveTransfer(config, transfer);
    }
    await this.within(config, token, transfer.state.folder_id);
    for (const [relative, bytes] of files) {
      const parts = relative.split("/");
      let parent = transfer.state.folder_id,
        prefix = "";
      for (const part of parts.slice(0, -1)) {
        prefix = prefix ? prefix + "/" + part : part;
        if (!Object.hasOwn(transfer.state.folders, prefix)) {
          const folder = await this.createFolder(config, token, parent, part);
          Object.defineProperty(transfer.state.folders, prefix, {
            value: folder.id,
            enumerable: true,
            writable: true,
            configurable: true,
          });
          await this.saveTransfer(config, transfer);
        }
        parent = transfer.state.folders[prefix];
        await this.within(config, token, parent);
      }
      await this.upload(
        config,
        token,
        transfer,
        parent,
        parts.at(-1),
        relative,
        bytes,
      );
    }
    const completion = Buffer.from(
      JSON.stringify({
        version: 1,
        inventory: payload.inventory,
        sha256: digest,
      }),
    );
    await this.upload(
      config,
      token,
      transfer,
      transfer.state.folder_id,
      "pari-delivery.json",
      "pari-delivery.json",
      completion,
    );
    const receipt = {
      destination_id: config.id,
      resource_id: transfer.state.folder_id,
      version: digest,
      sha256: digest,
      verified: true,
    };
    if (!(await this.verify(config, token, receipt)))
      throw Error("OUTPUT_VERIFICATION_FAILED");
    const historyDirectory = path.join(
      this.directory,
      "CloudTransferHistory",
      config.id,
    );
    await fs.mkdir(historyDirectory, { recursive: true });
    const temporary = path.join(
      historyDirectory,
      payload.idempotency_key + "." + randomUUID() + ".tmp",
    );
    await fs.writeFile(
      temporary,
      JSON.stringify({
        key: transfer.state.key,
        folder_id: transfer.state.folder_id,
        folders: transfer.state.folders,
        inventory_hash: digest,
      }),
      { flag: "wx", mode: 0o600 },
    );
    await fs.rename(
      temporary,
      path.join(historyDirectory, payload.idempotency_key + ".json"),
    );
    if (transfer.reference) await this.vault.revoke(transfer.reference.id);
    return { receipt };
  }
  async verify(config, token, receipt) {
    if (
      !receipt ||
      receipt.destination_id !== config.id ||
      !receipt.verified ||
      receipt.version !== receipt.sha256 ||
      !/^[a-f0-9]{64}$/.test(receipt.sha256)
    )
      return false;
    try {
      const root = await this.within(config, token, receipt.resource_id);
      if (!root.folder) return false;
      const completion = await this.childByName(
        config,
        token,
        root.id,
        "pari-delivery.json",
      );
      if (!completion || completion.size > 128 * 1024) return false;
      const marker = JSON.parse(
        (
          await this.downloadBytes(
            config,
            token,
            completion.id,
            hash(completion.eTag),
          )
        ).toString("utf8"),
      );
      if (
        marker.sha256 !== receipt.sha256 ||
        hash(JSON.stringify(marker.inventory)) !== receipt.sha256 ||
        !Array.isArray(marker.inventory) ||
        marker.inventory.length > 100
      )
        return false;
      let total = 0;
      for (const item of marker.inventory) {
        if (
          typeof item.path !== "string" ||
          item.path.length > 240 ||
          item.path
            .split("/")
            .some(
              (p) => !p || p === ".." || p === "." || /[\\:\x00-\x1f]/.test(p),
            )
        )
          return false;
        const resource = await this.request(
          token,
          this.itemPath(config.drive_id, root.id) +
            ":/" +
            item.path.split("/").map(encodeURIComponent).join("/"),
        );
        total += resource.size;
        if (total > MAX_BYTES || resource.size !== item.bytes) return false;
        const bytes = await this.downloadBytes(
          config,
          token,
          resource.id,
          hash(resource.eTag),
        );
        if (hash(bytes) !== item.sha256) return false;
      }
      const expected = new Set([
          "pari-delivery.json",
          ...marker.inventory.map((i) => i.path),
        ]),
        actual = new Set();
      const folders = [{ id: root.id, prefix: "" }];
      let visited = 0;
      while (folders.length) {
        if (++visited > 1000 || Date.now() > config.deadline) return false;
        const folder = folders.shift();
        const base = this.itemPath(config.drive_id, folder.id) + "/children";
        let cursor = null;
        do {
          if (++visited > 1000 || Date.now() > config.deadline) return false;
          const page = await this.request(token, this.cursor(cursor, base));
          if (!Array.isArray(page.value)) return false;
          for (const child of page.value) {
            const relative = folder.prefix + child.name;
            if (child.remoteItem) return false;
            if (child.folder)
              folders.push({ id: child.id, prefix: relative + "/" });
            else if (child.file) actual.add(relative);
            else return false;
            if (actual.size > 101 || folders.length > 1000) return false;
          }
          cursor = page["@odata.nextLink"] || null;
        } while (cursor);
      }
      if (
        actual.size !== expected.size ||
        [...actual].some((p) => !expected.has(p))
      )
        return false;
      return true;
    } catch {
      return false;
    }
  }
  async disconnect(id) {
    const config = await this.configuration(id);
    await this.auth.disconnect(config);
    return { disconnected: true };
  }
  close() {
    this.auth.close();
  }
}
module.exports = {
  Microsoft365Repositories,
  GRAPH,
  MAX_BYTES,
  hash,
  identifier,
  allowedFile,
  bytesBounded,
};
