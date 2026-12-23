const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

test('preload exposes repository UI operations and blocks privileged path registration and worker execution', async () => {
  let api;
  const forwarded = [];
  const electron = { contextBridge: { exposeInMainWorld: (_name, value) => { api = value; } },
    ipcRenderer: { invoke: async (_channel, request) => { forwarded.push(request); return { ok: true }; } } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../desktop/preload.cjs'), 'utf8'), { require: name => { assert.equal(name, 'electron'); return electron; } });
  for (const operation of ['repository.list','repository.browse','repository.document.queue','repository.select-folder','repository.queue.start','repository.job.retry','repository.queue.list','repository.documents','repository.preparation']) {
    assert.equal((await api.invoke(operation, {})).ok, true);
  }
  assert.equal(forwarded.length, 9);
  for (const operation of ['repository.create','repository.job.run','repository.output.import','repository.output.run','repository.cloud.register','microsoft365.repository','source.eligibility.apply','source.accounting.read','engine.queue','engine.start','workflow.tick','workflow.ready','workflow.authorize-host','fiscal.collect','fiscal.run','fiscal.reprocess','fiscal.company','fiscal.document.file','engine.run','engine.ingest','engine.report','engine.report.file']) assert.equal((await api.invoke(operation, {})).ok, false);
  assert.equal(forwarded.length, 9);
  assert.equal((await api.invoke('fiscal.reprocess.start', {})).ok, true);
  assert.equal(forwarded.length, 10);
});
