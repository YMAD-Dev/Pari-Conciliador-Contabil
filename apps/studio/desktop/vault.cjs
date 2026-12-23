const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

class NativeVault {
  constructor(directory, safeStorage) {
    this.file = path.join(directory, 'credentials.encrypted.json');
    this.safeStorage = safeStorage;
    this.mutations = Promise.resolve();
  }

  serializeMutation(action) {
    const result=this.mutations.then(action,action);
    this.mutations=result.catch(()=>{});
    return result;
  }

  async available() {
    // Evita qualquer provedor de fallback sem proteção real do SO.
    if (!['win32', 'darwin'].includes(process.platform)) return false;
    return this.safeStorage.isAsyncEncryptionAvailable();
  }

  async read() {
    try {
      const stat = await fs.lstat(this.file);
      if (stat.isSymbolicLink() || stat.size > 2 * 1024 * 1024) throw new Error('VAULT_INVALID');
      const data = JSON.parse(await fs.readFile(this.file, 'utf8'));
      if (data.schema_version !== 1 || !Array.isArray(data.entries) || data.entries.length > 200) throw new Error('VAULT_INVALID');
      return data;
    } catch (error) {
      if (error.code === 'ENOENT') return { schema_version: 1, entries: [] };
      throw new Error('Não foi possível abrir o cofre local. Preserve o arquivo e confira as permissões.');
    }
  }

  async write(data) {
    const serialized=JSON.stringify(data);
    if(Buffer.byteLength(serialized,'utf8')>2*1024*1024)throw new Error('O Cofre atingiu o limite de armazenamento. Revogue referências sem uso antes de adicionar novas credenciais.');
    await fs.mkdir(path.dirname(this.file), { recursive: true });
    const temporary = `${this.file}.${randomUUID()}.tmp`;
    await fs.writeFile(temporary, serialized, { encoding: 'utf8', flag: 'wx', mode: 0o600 });
    await fs.rename(temporary, this.file);
  }

  async list() {
    const data = await this.read();
    return data.entries.map(({ id, label, instance_id, created_at, revoked, purpose }) => ({ id, label, instance_id, created_at, revoked, purpose }));
  }

  async archiveRevoked() {
    return this.serializeMutation(()=>this.archiveRevokedUnlocked());
  }

  async archiveRevokedUnlocked() {
    // Startup maintenance only, before any credential writers are started.
    const data = await this.read();
    const revoked = data.entries.filter(entry => entry.revoked);
    if (!revoked.length) return { archived: 0 };
    const archiveFile = path.join(path.dirname(this.file), 'revoked-references.history.json');
    let archive = { schema_version: 1, entries: [] };
    try {
      const stat = await fs.lstat(archiveFile);
      if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 16 * 1024 * 1024) throw new Error('Historico do cofre invalido.');
      archive = JSON.parse(await fs.readFile(archiveFile, 'utf8'));
      if (archive.schema_version !== 1 || !Array.isArray(archive.entries)) throw new Error('Historico do cofre invalido.');
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
    const references = new Map(archive.entries.map(({ id, label, instance_id, created_at, purpose, archived_at }) => [id, { id, label, instance_id, created_at, purpose, archived_at, revoked: true }]));
    for (const { id, label, instance_id, created_at, purpose } of revoked) {
      if (!references.has(id)) references.set(id, { id, label, instance_id, created_at, purpose, revoked: true, archived_at: new Date().toISOString() });
    }
    archive.entries = [...references.values()];
    const temporary = `${archiveFile}.${randomUUID()}.tmp`;
    await fs.writeFile(temporary, JSON.stringify(archive), { encoding: 'utf8', flag: 'wx', mode: 0o600 });
    await fs.rename(temporary, archiveFile);
    // Persist history first: a retry after interruption can deduplicate it safely.
    await this.write({ schema_version: 1, entries: data.entries.filter(entry => !entry.revoked) });
    return { archived: revoked.length };
  }

  async store({ label, value, instance_id, purpose = 'generic' }) {
    return this.serializeMutation(()=>this.storeUnlocked({label,value,instance_id,purpose}));
  }

  async storeUnlocked({label,value,instance_id,purpose}) {
    if (!['generic', 'customer-eligibility-oauth','microsoft365-cache','microsoft365-transfer','fiscal-certificate-password','ai-provider'].includes(purpose)) throw new Error('Finalidade da credencial invalida.');
    if (!(await this.available())) throw new Error('O cofre seguro do sistema não está disponível. Nenhum segredo foi salvo.');
    if (typeof value !== 'string' || !value || value.length > (purpose.startsWith('microsoft365-') ? 128000 : 16000)) throw new Error('A credencial excede o limite do Cofre.');
    if (typeof label !== 'string' || !label.trim() || label.length > 80 || /[\x00-\x1f]/.test(label)) throw new Error('Preencha um nome válido para a credencial.');
    const data = await this.read();
    if (data.entries.length >= 200) throw new Error('O limite de referências do cofre foi atingido.');
    const id = randomUUID();
    const encrypted = await this.safeStorage.encryptStringAsync(JSON.stringify({ id, instance_id, value }));
    data.entries.push({ id, label: label.trim(), instance_id, created_at: new Date().toISOString(), revoked: false, purpose, encrypted: encrypted.toString('base64') });
    await this.write(data);
    return { id };
  }

  async revoke(id) {
    return this.serializeMutation(()=>this.revokeUnlocked(id));
  }

  async revokeUnlocked(id) {
    const data = await this.read();
    const entry = data.entries.find(item => item.id === id);
    if (!entry || entry.revoked) throw new Error('A referência não está ativa no cofre.');
    entry.revoked = true;
    delete entry.encrypted;
    await this.write(data);
    return { revoked: true };
  }

  async revokeInstance(instanceId) {
    return this.serializeMutation(()=>this.revokeInstanceUnlocked(instanceId));
  }

  async revokeInstanceUnlocked(instanceId) {
    const data = await this.read();
    for (const entry of data.entries.filter(item => item.instance_id === instanceId && !item.revoked)) {
      entry.revoked = true;
      delete entry.encrypted;
    }
    await this.write(data);
  }

  async replaceCache(id, instanceId, value, purpose='microsoft365-cache') {
    return this.serializeMutation(async()=>{
      if(typeof value!=='string' || !value || value.length>128000 || !await this.available())throw new Error('CACHE_INVALID');
      const data=await this.read();
      if(!['microsoft365-cache','microsoft365-transfer'].includes(purpose))throw new Error('CACHE_INVALID');
      const entry=data.entries.find(e=>e.id===id && e.instance_id===instanceId && e.purpose===purpose && !e.revoked);
      if(!entry)throw new Error('CACHE_REVOKED');
      entry.encrypted=(await this.safeStorage.encryptStringAsync(JSON.stringify({id,instance_id:instanceId,value}))).toString('base64');
      await this.write(data);
    });
  }

  // Uso somente pelo broker nativo/testes; nunca exposto no preload ou em RPC.
  async withCredential(id, instanceId, callback) {
    if (!(await this.available())) throw new Error('Cofre indisponível.');
    const data = await this.read();
    const entry = data.entries.find(item => item.id === id && item.instance_id === instanceId && !item.revoked);
    if (!entry) throw new Error('Referência não autorizada ou revogada.');
    const plaintext = await this.safeStorage.decryptStringAsync(Buffer.from(entry.encrypted, 'base64'));
    const secret = JSON.parse(plaintext.result);
    if (secret.id !== id || secret.instance_id !== instanceId) throw new Error('Escopo da credencial inválido.');
    if (plaintext.shouldReEncrypt) {
      await this.serializeMutation(async()=>{
        const latest=await this.read();
        const current=latest.entries.find(e=>e.id===id && !e.revoked && e.encrypted===entry.encrypted);
        if(current){current.encrypted=(await this.safeStorage.encryptStringAsync(plaintext.result)).toString('base64');await this.write(latest);}
      });
    }
    try { return await callback(secret.value); }
    finally { secret.value = ''; }
  }
}

module.exports = { NativeVault };
