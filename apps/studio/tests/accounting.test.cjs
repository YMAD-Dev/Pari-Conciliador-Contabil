const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {createHash}=require('node:crypto');
const {importEvidence,exportReport}=require('../desktop/accounting.cjs');

test('native accounting import binds fixed private handoff and blocks credentials',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-accounting-native-'));
 const filename=path.join(directory,'input.json');await fs.writeFile(filename,'{"synthetic":true}');
 const calls=[];const engine={request:async(op,payload)=>{calls.push({op,payload});return {};}};
 const dialog={showOpenDialog:async()=>({canceled:false,filePaths:[filename]})};const scope={source_instance_id:'s',company_code:'42'};
 await importEvidence({engine,directory,dialog,scope});
 assert.equal(calls[0].op,'engine.snapshot');assert.equal(calls[1].op,'engine.ingest');
 const handoff=calls[1].payload;assert.equal(handoff.company_code,'42');assert.equal(handoff.name,'input.json');assert.equal('path' in handoff,false);
 assert.equal((await fs.readFile(path.join(directory,'EngineIncoming',handoff.id+'.bin'),'utf8')),'{"synthetic":true}');
 await fs.writeFile(filename,'{"access_token":"synthetic-only"}');
 await assert.rejects(importEvidence({engine,directory,dialog,scope}),/credenciais/);
});

test('native report export checks hash and never overwrites a destination',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'pari-accounting-native-'));
 const id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee';const bytes=Buffer.from('{"accounting_approved":false}');
 const folder=path.join(directory,'EngineReports');await fs.mkdir(folder);await fs.writeFile(path.join(folder,id+'.json'),bytes);
 const metadata={id,size:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')};
 const engine={request:async()=>metadata};const output=path.join(directory,'report.json');const dialog={showSaveDialog:async()=>({canceled:false,filePath:output})};
 assert.equal((await exportReport({engine,directory,dialog,payload:{id}})).exported,true);
 await assert.rejects(exportReport({engine,directory,dialog,payload:{id}}),/EEXIST/);
 metadata.sha256='0'.repeat(64);await assert.rejects(exportReport({engine,directory,dialog,payload:{id}}),/Integridade/);
});
