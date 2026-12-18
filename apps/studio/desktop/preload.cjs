const { contextBridge, ipcRenderer } = require('electron');

const allowed = new Set([
  'app.snapshot', 'setup.save', 'settings.save', 'demo.load', 'demo.clear', 'demo.validate',
  'connector.install', 'connector.toggle', 'connector.configure', 'connector.remove', 'connector.test',
  'alterdata.discover',
  'vault.store', 'vault.revoke', 'profile.export-file', 'profile.import-file', 'manifest.inspect-file',
]);

contextBridge.exposeInMainWorld('pari', Object.freeze({
  invoke: async (operation, payload = {}) => {
    if (!allowed.has(operation)) return { ok: false, error: 'Esta operação não está disponível na interface.' };
    return ipcRenderer.invoke('pari:request', { operation, payload });
  },
}));
