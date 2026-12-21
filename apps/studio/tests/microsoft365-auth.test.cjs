const test=require('node:test');
const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');
const {Microsoft365Auth,networkClient,sameState,scopes}=require('../desktop/microsoft365-auth.cjs');

const config={id:'10000000-0000-4000-8000-000000000001',client_id:'20000000-0000-4000-8000-000000000002',tenant_id:'organizations',provider:'onedrive',access_mode:'input'};
function vault(){const entries=[];return {entries,list:async()=>entries.map(({value,...r})=>r),
 store:async r=>{const id=randomUUID();entries.push({...r,id,revoked:false});return{id};},
 revoke:async id=>{entries.find(e=>e.id===id).revoked=true;},revokeInstance:async id=>{entries.filter(e=>e.instance_id===id).forEach(e=>e.revoked=true);},
 withCredential:async(id,instance,fn)=>{const e=entries.find(e=>e.id===id && e.instance_id===instance && !e.revoked);if(!e)throw Error('revoked');return fn(e.value);},
 replaceCache:async(id,instance,value)=>{const e=entries.find(e=>e.id===id && e.instance_id===instance && !e.revoked);if(!e)throw Error('revoked');e.value=value;}};}

test('Microsoft PKCE stays in native host and persists only purpose-scoped cache',async()=>{
 const store=vault();let authParameters,tokenParameters;
 const app={getAuthCodeUrl:async p=>{authParameters=p;return 'https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize';},
  acquireTokenByCode:async p=>{tokenParameters=p;return{account:{homeAccountId:'account-fixture'}};},
  getTokenCache:()=>({serialize:()=>'{"cache":"synthetic"}'})};
 const auth=new Microsoft365Auth({vault:store,applicationFactory:()=>app,openExternal:async()=>{
  const bad=await fetch(`${authParameters.redirectUri}?state=wrong&code=synthetic`);assert.equal(bad.status,400);
  await fetch(`${authParameters.redirectUri}?state=${authParameters.state}&code=synthetic`);
 }});
 await auth.start(config);await auth.sessions.get(config.id).task;
 assert.equal((await auth.status(config)).status,'connected');assert.equal(authParameters.codeChallengeMethod,'S256');
 assert.ok(tokenParameters.codeVerifier.length>=43);assert.equal(store.entries[0].purpose,'microsoft365-cache');
 assert.equal(JSON.stringify(await auth.status(config)).includes('cache-fixture'),false);
 await auth.disconnect(config);assert.equal((await auth.status(config)).status,'disconnected');
});

test('silent refresh uses own cache and revoked credentials cannot be reused',async()=>{
 const store=vault();await store.store({instance_id:config.id,purpose:'microsoft365-cache',value:JSON.stringify({client_id:config.client_id,tenant_id:config.tenant_id,account_id:'account',cache:'{}'})});
 let refreshes=0;
 const auth=new Microsoft365Auth({vault:store,applicationFactory:()=>({getTokenCache:()=>({deserialize:()=>{},serialize:()=>'{"renewed":true}',getAccountByHomeId:async()=>({})}),
  acquireTokenSilent:async()=>{refreshes++;return{accessToken:'synthetic-access-token'};}})});
 assert.equal(await auth.withToken(config,async token=>token==='synthetic-access-token'?'metadata-only':null),'metadata-only');
 assert.equal(refreshes,1);await store.revokeInstance(config.id);
 await assert.rejects(auth.withToken(config,async()=>{}),/MICROSOFT_SIGN_IN_REQUIRED/);assert.equal(refreshes,1);
});

test('Microsoft validates authority, state, account identity and fixed-origin networking',async()=>{
 assert.equal(sameState('wrong','expected'),false);assert.deepEqual(scopes({...config,provider:'sharepoint'}),['https://graph.microsoft.com/Sites.Selected']);
 const auth=new Microsoft365Auth({vault:vault()});
 assert.throws(()=>auth.application({...config,tenant_id:'https://untrusted.invalid'}),/MICROSOFT_CONFIG_INVALID/);
 let called=false;const network=networkClient(async()=>{called=true;});
 await assert.rejects(network.sendGetRequestAsync('https://untrusted.invalid/token',{}),/MICROSOFT_ORIGIN_REJECTED/);assert.equal(called,false);
 const store=vault();await store.store({instance_id:config.id,purpose:'microsoft365-cache',value:JSON.stringify({client_id:config.client_id,tenant_id:config.tenant_id,account_id:'other',cache:'{}'})});
 const bound=new Microsoft365Auth({vault:store});
 await assert.rejects(bound.withToken({...config,account_id:'expected'},async()=>{}),/MICROSOFT_ACCOUNT_CHANGED/);
});
