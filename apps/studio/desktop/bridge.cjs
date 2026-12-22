const { spawn } = require('node:child_process');
const path = require('node:path');
const readline = require('node:readline');

class EngineBridge {
  constructor({ app, dataDirectory, pythonPath, hostRequestHandler }) {
    this.pending = new Map();
    this.sequence = 0;
    this.hostRequestHandler = hostRequestHandler;
    const sourceRoot = path.resolve(__dirname, '../../..');
    const executable = app.isPackaged ? path.join(process.resourcesPath, 'engine', 'pari-engine.exe') : pythonPath || 'python';
    const args = app.isPackaged ? ['--data-dir', dataDirectory] : ['-m', 'pari_core.studio_bridge', '--data-dir', dataDirectory];
    const environment = {};
    for (const key of ['SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'LOCALAPPDATA', 'PATH', 'PATHEXT', 'USERPROFILE']) {
      if (process.env[key]) environment[key] = process.env[key];
    }
    environment.PYTHONUTF8 = '1';
    environment.PYTHONIOENCODING = 'utf-8';
    this.workerOptions = { executable, args, cwd: app.isPackaged ? process.resourcesPath : sourceRoot, env: environment };
    this.workers = new Map();
    this.process = spawn(executable, args, { cwd: app.isPackaged ? process.resourcesPath : sourceRoot,
      windowsHide: true, env: environment, stdio: ['pipe', 'pipe', 'pipe'], shell: false });
    // Não encaminhar stdout/stderr bruto a logs, UI ou arquivos.
    this.process.stderr.on('data', () => {});
    const lines = readline.createInterface({ input: this.process.stdout });
    lines.on('line', line => {
      if (line.length > 1024 * 1024) return this.close();
      try {
        const result = JSON.parse(line);
        if (result?.type === 'host_request') {
          void this.handleHostRequest(result);
          return;
        }
        const request = this.pending.get(result.id);
        if (!request) return;
        this.pending.delete(result.id);
        clearTimeout(request.timer);
        if (result.ok) request.resolve(result.data);
        else request.reject(new Error(typeof result.error === 'string' ? result.error : 'A operação local falhou.'));
      } catch { this.close(); }
    });
    this.process.once('error', () => this.fail());
    this.process.once('exit', () => this.fail());
  }

  async handleHostRequest(message, source = this.process) {
    const requestId = message.request_id;
    const respond = response => {
      if (!Number.isSafeInteger(requestId) || requestId < 1 || source.killed || source.stdin.destroyed) return;
      source.stdin.write(`${JSON.stringify({ type: 'host_response', request_id: requestId, ...response })}\n`,()=>{});
    };
    if (!Number.isSafeInteger(requestId) || requestId < 1 || typeof message.operation !== 'string'
        || !message.payload || typeof message.payload !== 'object' || Array.isArray(message.payload)
        || JSON.stringify(message).length > 64 * 1024 || typeof this.hostRequestHandler !== 'function') {
      respond({ ok: false, error: 'HOST_REQUEST_REJECTED' });
      return;
    }
    try {
      respond({ ok: true, data: await this.hostRequestHandler(message.operation, message.payload,{isActive:()=>!source.killed&&!source.stdin.destroyed}) });
    } catch (error) {
      const code = typeof error?.message === 'string' && /^[A-Z][A-Z0-9_]{2,63}$/.test(error.message)
        ? error.message : 'HOST_REQUEST_FAILED';
      respond({ ok: false, error: code });
    }
  }

  request(operation, payload = {}) {
    if (this.failed || this.pending.size >= 32) return Promise.reject(new Error('O motor local está indisponível. Reinicie o Pari e tente novamente.'));
    return new Promise((resolve, reject) => {
      const id = ++this.sequence;
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error('O motor local demorou a responder. Confira a operação antes de tentar novamente.'));
      }, ['alterdata.discover', 'source.directory', 'source.summary','source.accounting.read'].includes(operation) || operation.startsWith('repository.') ? 120000 : 15000);
      this.pending.set(id, { resolve, reject, timer });
      this.process.stdin.write(`${JSON.stringify({ id, operation, payload })}\n`, error => {
        if (error) this.fail();
      });
    });
  }

  async startRepositoryJob(id, output = false, index = false) {
    if (typeof id !== 'string' || !/^[a-f0-9-]{36}$/.test(id) || this.workers.size >= 2 || this.workers.has(id)) throw new Error('Selecione uma tarefa disponível na fila.');
    const { executable, args, cwd, env } = this.workerOptions;
    const child = spawn(executable, [...args, '--repository-job', id, ...(output ? ['--output-job'] : []), ...(index ? ['--index-job'] : [])], { cwd, env, windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'ignore'] });
    const timer = setTimeout(() => { child.kill(); if (this.workers.get(id) === child) this.workers.delete(id); }, output ? 590000 : 110000);
    let bytes = 0;
    child.stdout.on('data', chunk => { bytes += chunk.length; if (bytes > 65536) child.kill(); });
    const lines=readline.createInterface({input:child.stdout});
    lines.on('line',line=>{try{const message=JSON.parse(line);if(message?.type==='host_request')void this.handleHostRequest(message,child);}catch{child.kill();}});
    const finish = () => { clearTimeout(timer); if (this.workers.get(id) === child) this.workers.delete(id); };
    child.once('error', finish);
    child.once('close', finish);
    this.workers.set(id, child);
    await new Promise((resolve, reject) => { child.once('spawn', resolve); child.once('error', () => reject(new Error('Não foi possível iniciar a preparação do documento.'))); });
    return { started: true };
  }

  async startFiscalJob(id, reprocess=false, accounting=false) {
    return this.startTaskJob(accounting?'--engine-job':'--fiscal-job',id,reprocess?['--fiscal-reprocess']:[]);
  }

  async startWorkflowJob(id) {return this.startTaskJob('--workflow-job',id);}

  async startTaskJob(flag,id,extra=[]) {
    if(!/^[a-f0-9-]{36}$/.test(id)||this.workers.size>=2)throw new Error('Aguarde a conclusão das tarefas em andamento.');
    if(this.workers.has(id))return {started:true};
    const options=this.workerOptions;
    const child=spawn(options.executable,[...options.args,flag,id,...extra],{cwd:options.cwd,env:options.env,windowsHide:true,shell:false,stdio:['pipe','pipe','pipe']});
    child.stderr.on('data',()=>{});
    const timer=setTimeout(()=>child.kill(),95000);
    let bytes=0;
    child.stdout.on('data',chunk=>{bytes+=chunk.length;if(bytes>65536)child.kill();});
    const lines=readline.createInterface({input:child.stdout});
    lines.on('line',line=>{try{const message=JSON.parse(line);if(message?.type==='host_request')void this.handleHostRequest(message,child);}catch{child.kill();}});
    const finish=()=>{clearTimeout(timer);if(this.workers.get(id)===child)this.workers.delete(id);};
    child.once('error',finish);child.once('close',finish);this.workers.set(id,child);
    await new Promise((resolve,reject)=>{child.once('spawn',resolve);child.once('error',()=>reject(new Error('Não foi possível iniciar a consulta fiscal.')));});
    return {started:true};
  }

  fail() {
    this.failed = true;
    for (const item of this.pending.values()) {
      clearTimeout(item.timer);
      item.reject(new Error('O motor local foi interrompido. Reinicie o aplicativo para continuar.'));
    }
    this.pending.clear();
  }

  close() {
    for (const child of this.workers.values()) child.kill();
    this.workers.clear();
    this.fail();
    this.process.stdin.end();
    this.process.kill();
  }
}

module.exports = { EngineBridge };
