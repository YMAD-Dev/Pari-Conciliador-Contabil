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

  async handleHostRequest(message) {
    const requestId = message.request_id;
    const respond = response => {
      if (!Number.isSafeInteger(requestId) || requestId < 1 || this.process.killed) return;
      this.process.stdin.write(`${JSON.stringify({ type: 'host_response', request_id: requestId, ...response })}\n`);
    };
    if (!Number.isSafeInteger(requestId) || requestId < 1 || typeof message.operation !== 'string'
        || !message.payload || typeof message.payload !== 'object' || Array.isArray(message.payload)
        || JSON.stringify(message).length > 64 * 1024 || typeof this.hostRequestHandler !== 'function') {
      respond({ ok: false, error: 'HOST_REQUEST_REJECTED' });
      return;
    }
    try {
      respond({ ok: true, data: await this.hostRequestHandler(message.operation, message.payload) });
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
      }, ['alterdata.discover', 'source.directory', 'source.summary'].includes(operation) ? 120000 : 15000);
      this.pending.set(id, { resolve, reject, timer });
      this.process.stdin.write(`${JSON.stringify({ id, operation, payload })}\n`, error => {
        if (error) this.fail();
      });
    });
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
    this.fail();
    this.process.stdin.end();
    this.process.kill();
  }
}

module.exports = { EngineBridge };
