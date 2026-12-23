const { contextBridge, ipcRenderer } = require('electron');

const allowed = new Set([
  'workflow.upgrade','workflow.create','workflow.snapshot','workflow.action','workflow.layout','workflow.folder.decide','workflow.folder.map',
  'engine.snapshot','engine.input.select','engine.report.export',
  'fiscal.status','fiscal.certificate.select','fiscal.certificate.revoke','fiscal.snapshot','fiscal.queue','fiscal.start','fiscal.document.export','fiscal.cursor.adopt',
  'fiscal.reprocess.start',
  'app.snapshot', 'setup.save', 'settings.save', 'demo.load', 'demo.clear', 'demo.validate',
  'connector.install', 'connector.toggle', 'connector.configure', 'connector.remove', 'connector.test',
  'source.profile.import-file', 'source.directory', 'source.companies', 'source.context', 'source.summary',
  'source.provider.status', 'source.provider.configure-file', 'source.provider.credentials-file', 'source.provider.refresh',
  'alterdata.discover', 'nibo.mcp.connect', 'nibo.mcp.status', 'nibo.mcp.clients', 'nibo.mcp.disconnect',
  'vault.store', 'vault.revoke', 'profile.export-file', 'profile.import-file', 'manifest.inspect-file',
  'repository.list','repository.browse','repository.document.queue','repository.queue.list','repository.documents','repository.preparation',
  'repository.select-folder','repository.queue.start','repository.job.retry',
  'repository.output.select-package','repository.output.packages','repository.output.review','repository.output.queue',
  'repository.output.jobs','repository.output.start','repository.output.retry',
  'repository.mapping.list','repository.mapping.save','repository.index.queue','repository.index.jobs',
  'repository.index.resources','repository.index.resume','repository.index.start',
  'microsoft365.list','microsoft365.create','microsoft365.connect','microsoft365.disconnect',
  'microsoft365.roots','microsoft365.folders','microsoft365.bind',
]);

contextBridge.exposeInMainWorld('pari', Object.freeze({
  invoke: async (operation, payload = {}) => {
    if (!allowed.has(operation)) return { ok: false, error: 'Esta operação não está disponível na interface.' };
    return ipcRenderer.invoke('pari:request', { operation, payload });
  },
}));
