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
  for (const operation of ['ai.interpret.result','ai.interpret.context','ai.shell','repository.create','repository.job.run','repository.output.import','repository.output.run','repository.cloud.register','microsoft365.repository','source.eligibility.apply','source.accounting.read','engine.queue','engine.start','workflow.tick','workflow.ready','workflow.authorize-host','fiscal.collect','fiscal.run','fiscal.reprocess','fiscal.company','fiscal.document.file','engine.run','engine.ingest','engine.report','engine.report.file']) assert.equal((await api.invoke(operation, {})).ok, false);
  assert.equal(forwarded.length, 9);
  assert.equal((await api.invoke('fiscal.reprocess.start', {})).ok, true);
  assert.equal(forwarded.length, 10);
});

test('assistant native activity subscription filters sessions and removes its listener',async()=>{
 let api;let listener;const calls=[];let removed=false;
 const electron={contextBridge:{exposeInMainWorld:(_name,value)=>api=value},ipcRenderer:{
  invoke:async(_channel,request)=>{calls.push(request);return {ok:true};},
  on:(channel,callback)=>{assert.equal(channel,'pari:assistant-activity');listener=callback;},
  removeListener:(channel,callback)=>{assert.equal(channel,'pari:assistant-activity');assert.equal(callback,listener);removed=true;}
 }};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../desktop/preload.cjs'),'utf8'),{require:()=>electron});
 const id=require('node:crypto').randomUUID();const events=[];const stop=api.watchAssistant(id,event=>events.push(event));
 listener({}, {session_id:'other',sequence:1});listener({}, {session_id:id,sequence:2});assert.equal(events.length,1);assert.equal(events[0].sequence,2);
 assert.equal(calls[0].operation,'ai.activity.subscribe');stop();assert.equal(removed,true);assert.equal(calls[1].operation,'ai.activity.unsubscribe');
});
