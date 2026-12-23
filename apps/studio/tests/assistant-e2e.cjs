const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');const {_electron:electron,expect}=require('@playwright/test');const AxeBuilder=require('@axe-core/playwright').default;
const {Client}=require('@modelcontextprotocol/sdk/client/index.js');const {StdioClientTransport}=require('@modelcontextprotocol/sdk/client/stdio.js');
const core=path.resolve(__dirname,'../../..');const release=path.resolve(process.argv[2]);
(async()=>{
 const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-assistant-'));const local=path.join(scratch,'LocalAppData');let app,page,client;
 const env={...process.env,LOCALAPPDATA:local,PARI_TEST_HIDDEN:'1'};delete env.ELECTRON_RUN_AS_NODE;delete env.NODE_OPTIONS;
 try{
  const seeded=spawnSync('python',[path.join(core,'tests/seed_repository_e2e.py'),path.join(local,'Pari/Studio/Database')],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(seeded.status,0,seeded.stderr);
  const launch=async()=>{app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env});page=await app.firstWindow();await page.getByRole('button',{name:'Assistente',exact:true}).click();};
  await launch();await expect(page.getByRole('heading',{name:'Assistente',exact:true})).toBeVisible();await expect(page.getByText('Modo local · pedidos de conciliação')).toBeVisible();
  await page.getByLabel('Seu pedido').fill('Concilie a Empresa Sintética');await page.getByRole('button',{name:'Enviar pedido',exact:true}).click();await expect(page.getByText('Quais anos deseja conciliar?',{exact:true})).toBeVisible();
  await page.getByLabel('Seu pedido').fill('2024 e 2025');await page.getByRole('button',{name:'Enviar pedido',exact:true}).click();await expect(page.getByRole('region',{name:'Proposta de conciliação'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Iniciar conciliação',exact:true})).toBeDisabled();const before=await page.evaluate(()=>window.pari.invoke('workflow.snapshot',{}));assert.equal(before.data.runs.length,0);
  const access=await new AxeBuilder({page}).setLegacyMode(true).withTags(['wcag2a','wcag2aa','wcag21aa','wcag22aa']).analyze();assert.deepEqual(access.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})),[]);
  await page.screenshot({path:path.join(scratch,'assistant-proposal.png'),animations:'disabled',timeout:5000}).catch(()=>{});
  await page.getByLabel('Consulta à SEFAZ').selectOption('no');await page.getByRole('button',{name:'Iniciar conciliação',exact:true}).click();await expect(page.getByRole('button',{name:'Abrir fluxo',exact:true})).toBeVisible();
  const sessions=await page.evaluate(()=>window.pari.invoke('ai.snapshot',{}));const own=sessions.data.sessions.find(s=>s.state==='approved');assert.ok(own);
  const snapshot=await page.evaluate(id=>window.pari.invoke('ai.snapshot',{id}),own.id);assert.ok(snapshot.data.selected.workflow_id);const run=await page.evaluate(id=>window.pari.invoke('workflow.snapshot',{id}),snapshot.data.selected.workflow_id);assert.deepEqual(run.data.selected.request.years,[2024,2025]);assert.equal(run.data.selected.request.fiscal_authorized,false);
  await page.evaluate(id=>{window.__assistantEvents=[];window.__stopAssistant=window.pari.watchAssistant(id,event=>window.__assistantEvents.push(event));},own.id);
  await page.getByRole('button',{name:'Cancelar execução',exact:true}).click();await expect(page.getByText('Conversa cancelada. Abra uma nova conversa para outro pedido.',{exact:true})).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>window.__assistantEvents.some(e=>e.activity.state==='cancelled'))).toBe(true);
  await page.evaluate(()=>window.__stopAssistant());
  await app.close();app=null;await launch();await page.getByRole('complementary',{name:'Conversas salvas'}).getByRole('button').first().click();await expect(page.getByText('Conversa cancelada. Abra uma nova conversa para outro pedido.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Configurar assistente',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByLabel('Interpretação').selectOption('openai');await expect(dialog.getByLabel('Chave da API')).toBeVisible();await expect(dialog.getByRole('button',{name:'Salvar provedor',exact:true})).toBeDisabled();await dialog.getByText('Conectar outra IA por MCP',{exact:true}).click();await dialog.getByRole('button',{name:'Mostrar configuração MCP',exact:true}).click();await expect(dialog.getByLabel('Configuração MCP')).toHaveValue(/--mcp/);const cfg=JSON.parse(await dialog.getByLabel('Configuração MCP').inputValue()).mcpServers.pari;assert.ok(cfg.args.includes('--mcp'));
  await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
  // Real SDK client against the packaged stdio server, sharing only the synthetic profile.
  client=new Client({name:'pari-native-acceptance',version:'1.0.0'});const transport=new StdioClientTransport({...cfg,env,stderr:'pipe'});await client.connect(transport);const tools=await client.listTools();assert.equal(tools.tools.length,3);assert.ok(!tools.tools.some(t=>t.name.includes('approve')));
  const forbidden=await client.callTool({name:'pari_session_status',arguments:{id:own.id}});assert.equal(forbidden.isError,true);
  const proposed=await client.callTool({name:'pari_propose_reconciliation',arguments:{company_query:'Empresa Sintética',years:[2025]}});assert.equal(proposed.isError,false);const remote=JSON.parse(proposed.content[0].text);assert.equal(remote.selected.proposal.status,'ready');assert.equal(remote.selected.workflow_id,null);assert.equal('sessions' in remote,false);
  const status=await client.callTool({name:'pari_session_status',arguments:{id:remote.selected.id}});assert.equal(status.isError,false);
  const refused=await client.callTool({name:'pari_propose_reconciliation',arguments:{company_query:'Empresa Sintética',years:[2025],fiscal_authorized:true}});assert.equal(refused.isError,true);
  await expect.poll(async()=>await page.getByRole('complementary',{name:'Conversas salvas'}).getByRole('button').count()).toBe(2);
  await page.getByRole('complementary',{name:'Conversas salvas'}).getByRole('button').first().click();await expect(page.getByRole('button',{name:'Iniciar conciliação',exact:true})).toBeDisabled();
  await page.setViewportSize({width:390,height:844});const mobile=await new AxeBuilder({page}).setLegacyMode(true).withTags(['wcag2a','wcag2aa','wcag21aa','wcag22aa']).analyze();assert.deepEqual(mobile.violations.map(v=>v.id),[]);await page.screenshot({path:path.join(scratch,'assistant-mobile.png'),fullPage:true,animations:'disabled',timeout:5000}).catch(()=>{});
  console.log(JSON.stringify({status:'PASS',packaged:true,synthetic:true,natural_request:true,clarification:true,persistent_sessions:true,explicit_fiscal_decision:true,same_workflow:true,cancelled:true,real_activity:true,native_event_stream:true,provider_form:true,mcp_sdk_interoperability:true,mcp_session_scope:true,mcp_desktop_approval:true,desktop_mobile_accessibility:true,scratch}));
 }catch(error){if(page)await page.screenshot({path:path.join(scratch,'failure.png'),fullPage:true}).catch(()=>{});console.error('ASSISTANT_E2E_SCRATCH='+scratch);throw error;}
 finally{if(client)await client.close();if(app)await app.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
