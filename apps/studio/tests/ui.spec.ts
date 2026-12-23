import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const windowMocks = `(() => {
  const demo = {
    synthetic: true, opening_minor: 300000, closing_minor: 720000,
    companies: [{id:'demo-a',name:'Horizonte Serviços',initials:'HS'}],
    transactions: [{id:'demo-t1',date:'2026-01-05',description:'Recebimento de serviços',amount_minor:450000,kind:'Entrada'}],
    reconciliations: [{id:'demo-r1',company:'Horizonte Serviços',initials:'HS',period:'01/2026',records:1,state:'ready',label:'Pronta para conferir'}],
  };
  const prefs = {workspace_name:'Meu espaço',default_year:new Date().getFullYear(),onboarding_complete:false,demo_loaded:false,revision:1};
  const instance=[]; const credentials=[]; const catalog=[
    {id:'demo.accounting',name:'Contabilidade demonstrativa',version:'1.0.0',category:'accounting',author:'Projeto Pari',license:'Apache-2.0',distribution:'public',capabilities:['companies.read','accounting.read'],required_permissions:['synthetic.read']},
    {id:'demo.documents',name:'Documentos demonstrativos',version:'1.0.0',category:'document-repository',author:'Projeto Pari',license:'Apache-2.0',distribution:'public',capabilities:['documents.browse'],required_permissions:['synthetic.read']},
    {id:'alterdata.postgres',name:'Alterdata PostgreSQL',version:'0.1.0',category:'accounting',author:'Projeto Pari',license:'Apache-2.0',distribution:'public',capabilities:['catalog.discover','company.coverage.discover'],required_permissions:['accounting.catalog.read']}
  ];
  catalog.push({id:'nibo.contador.mcp',name:'Nibo Contador (MCP)',version:'0.1.0',category:'document-repository',author:'Projeto Pari',license:'Apache-2.0',distribution:'public',capabilities:['nibo.mcp.tools','nibo.clients.read'],required_permissions:['nibo.mcp.read']});
  let niboStatus={status:'disconnected',message:'Conecte sua conta.',tools:[]};
  let sourceEligible=false;
  const repositories=[]; const repositoryJobs=[]; const stagedDocuments=[];
  const cloudConnections=[];
  const sourceCompany=()=>({external_id:'42',name:'Empresa sintetica',tax_id:'04252011000110',identity_state:'unique_valid_format',eligible:sourceEligible,eligibility:sourceEligible?'active':'PENDING_PROVIDER',valid_until:sourceEligible?new Date(Date.now()+900000).toISOString():null});
  let app;
  const bootstrap=()=>({preferences:{...prefs},catalog,instances:instance.map(x=>({...x})),credentials:credentials.map(x=>({...x})),audit_count:0,
    dashboard:prefs.demo_loaded?demo:{synthetic:false,companies:[],transactions:[],reconciliations:[],opening_minor:null,closing_minor:null},
    native:{version:'0.1.0',vault_available:true,platform:'win32',storage:'Neste computador',packaged:false}});
  window.pari={invoke:async(op,p={})=>{ try {
    if(op==='fiscal.status')return {ok:true,data:{runtime_available:true,bindings:[]}};
    if(op==='engine.snapshot')return {ok:true,data:{runs:[],inputs:[]}};
    if(op==='workflow.snapshot')return {ok:true,data:window.__workflowFixture||{runs:[],selected:null,nodes:[],events:[]}};
    if(op==='workflow.create'){window.__workflowCreate=p;return {ok:true,data:{id:'created-workflow'}};}
    if(op==='workflow.folder.map'){window.__folderMap=p;return {ok:true,data:{saved:true}};}
    if(op==='workflow.folder.decide'){window.__folderDecision=p;window.__workflowFixture.nodes.find(n=>n.id===p.node_id).discovery.decision_pending=true;return {ok:true,data:{saved:true}};}
    if(op==='fiscal.snapshot')return {ok:true,data:{jobs:[],documents:[{id:p.before_nsu?'older-document':'newer-document',kind:'summary',issued_on:new Date().toISOString().slice(0,10),total_minor:p.before_nsu?9007199254740991:12345,fiscal_key:(p.before_nsu?'4':'3').repeat(44),sha256:'d'.repeat(64),identity_state:'authenticated-distribution'}],cursor:null,period_complete:false,next_cursor:p.before_nsu?null:'000000000000200'}};
    if(op==='microsoft365.list')return {ok:true,data:{connections:cloudConnections.map(c=>({...c}))}};
    if(op==='microsoft365.create'){cloudConnections.push({id:'cloud-test',label:p.label,provider:p.provider,access_mode:p.access_mode,bound:false,status:'disconnected',message:'Entre na conta.'});return {ok:true,data:{id:'cloud-test'}};}
    if(op==='microsoft365.connect'){cloudConnections[0].status='connected';cloudConnections[0].message='Conta autorizada.';return {ok:true,data:{status:'connected'}};}
    if(op==='microsoft365.roots')return {ok:true,data:{folders:[{drive_id:'drive-test',id:'drive-root',name:'Biblioteca sintética'}]}};
    if(op==='microsoft365.folders')return {ok:true,data:{folders:p.folder_id==='drive-root'?[{drive_id:'drive-test',id:'clients',name:'Clientes sintéticos'}]:[],next_cursor:null}};
    if(op==='microsoft365.bind'){cloudConnections[0].bound=true;repositories.push({id:'cloud-test',label:cloudConnections[0].label,kind:'cloud',provider:'microsoft365',access_mode:'input',root_path:'Microsoft 365',enabled:true});return {ok:true,data:{id:'cloud-test'}};}
    if(op==='repository.mapping.list')return {ok:true,data:{mappings:[]}};
    if(op==='repository.index.jobs')return {ok:true,data:{jobs:[]}};
    if(op==='repository.index.resources')return {ok:true,data:{resources:[],known:0,available:null}};
    if(op==='repository.output.packages')return {ok:true,data:{packages:[]}};
    if(op==='repository.output.jobs')return {ok:true,data:{jobs:[]}};
    if(op==='repository.list')return {ok:true,data:{repositories:window.__repositoryFixture||[...repositories]}};
    if(op==='repository.preparation'){
      const fixture=window.__preparationFixture||{jobs:repositoryJobs,documents:stagedDocuments};
      const scoped=j=>(!p.company_code||j.company_code===p.company_code)&&(!p.source_instance_id||!j.source_instance_id||j.source_instance_id===p.source_instance_id);
      const all=fixture.jobs.filter(scoped),docs=fixture.documents.filter(scoped),pending=all.filter(j=>j.state!=='succeeded');const size=p.page_size||10;
      const qo=Math.min(p.queue_offset||0,Math.max(0,Math.floor((pending.length-1)/size)*size)),dof=Math.min(p.document_offset||0,Math.max(0,Math.floor((docs.length-1)/size)*size));
      return {ok:true,data:{summary:{total:all.length,pending:pending.length,succeeded:all.length-pending.length,attention:pending.filter(j=>['blocked','failed','interrupted'].includes(j.state)).length,documents:docs.length},jobs:pending.slice(qo,qo+size),documents:docs.slice(dof,dof+size),queue_offset:qo,document_offset:dof,page_size:size}};
    }
    if(op==='repository.queue.list')return {ok:true,data:{jobs:repositoryJobs.map(j=>({...j}))}};
    if(op==='repository.documents')return {ok:true,data:{documents:[...stagedDocuments]}};
    if(op==='repository.select-folder'){repositories.push({id:'repository-test',label:p.label,kind:'filesystem',root_path:'/demo/documents',enabled:true});return {ok:true,data:{id:'repository-test'}};}
    if(op==='repository.browse')return {ok:true,data:{folder_id:'',parent_id:null,folders:[],resources:[{resource_id:'relatorio.pdf',name:'relatorio.pdf',size:120,version:'a'.repeat(64)}],next_cursor:null}};
    if(op==='repository.document.queue'){repositoryJobs.push({id:'job-test',repository_label:repositories[0].label,repository_id:p.id,resource_id:p.resource_id,company_code:p.company_code,state:'queued',attempts:0,error_code:null});return {ok:true,data:{id:'job-test',state:'queued'}};}
    if(op==='repository.queue.start'){repositoryJobs[0].state='succeeded';stagedDocuments.push({id:'document-test',company_code:'42',size:120,sha256:'d'.repeat(64),source_count:1,identity_state:'unverified'});return {ok:true,data:{started:true}};}
    if(op==='nibo.mcp.connect'){niboStatus={status:'waiting',message:'Autorize o Pari no navegador.',tools:[]};return {ok:true,data:niboStatus};}
    if(op==='nibo.mcp.status')return {ok:true,data:niboStatus};
    if(op==='source.provider.status')return {ok:true,data:{configured:true,credential_active:true,provider_label:'Provedor sintetico'}};
    if(op==='source.summary')return {ok:true,data:{status:'PARTIAL',aggregates_only:true,sources:[{schema:'accounting',relation:'entries00042',records:3,status:'PARTIAL',classifications:[{dimension:'category',label:'Categoria revisada',status:'UNMAPPED_CODES',groups:[{source_code:'X',label:'Tipo documentado',records:2,mapped:true},{source_code:'Z',label:'Sem classificacao confirmada',records:1,mapped:false}]}],link_coverage:{source_records:4,null_reference_records:0,missing_reference_records:1}}]}};
    if(op==='source.provider.refresh'){sourceEligible=true;credentials.push({id:'provider-credential',label:'Provider OAuth',instance_id:p.id,purpose:'customer-eligibility-oauth',revoked:false});return {ok:true,data:{active:1,source_records:1,valid_until:new Date(Date.now()+900000).toISOString()}};}
    if(op==='source.companies')return {ok:true,data:{companies:[sourceCompany(),{external_id:'43',name:'Empresa inativa',tax_id:'',identity_state:'unique_valid_format',eligible:false,eligibility:'unknown',valid_until:null},{external_id:'44',name:'Empresa vencida',tax_id:'',identity_state:'unique_valid_format',eligible:true,eligibility:'active',valid_until:'2000-01-01T00:00:00Z'}]}};
    if(op==='source.context')return {ok:true,data:{company:sourceCompany(),locations:[{database:'ledger',schema:'accounting',relation:'entries00042',module:'accounting',entity:'entries',scope:'reviewed_suffix',period_columns:['entry_date'],dimensions:{category:{label:'Categoria revisada',labels:{X:'Tipo documentado'},notes:'Regra da instalacao'}}}],total_locations:1,offset:0,next_offset:null,schema_fingerprint:'synthetic',captured_at:new Date().toISOString(),collection_allowed:sourceEligible,reason:sourceEligible?'ELIGIBLE':'PENDING_PROVIDER'}};
    if(op==='app.snapshot')return {ok:true,data:bootstrap()};
    if(op==='setup.save'){Object.assign(prefs,{workspace_name:p.workspace_name,default_year:p.default_year,onboarding_complete:true,demo_loaded:p.mode==='demo',revision:prefs.revision+1});}
    if(op==='demo.load')prefs.demo_loaded=true;
    if(op==='demo.clear')prefs.demo_loaded=false;
    if(op==='demo.validate')return {ok:true,data:{status:'PASS',synthetic:true,records:1,message:'Saldo inicial e final conferidos.'}};
    if(op==='connector.install'){const m=catalog.find(x=>x.id===p.connector_id);instance.push({id:'instance-'+(instance.length+1),connector_id:m.id,label:p.label,manifest:m,enabled:true,sample_size:p.sample_size,configuration:p,state:'not_tested',last_tested:null,last_result:null});}
    if(op==='connector.toggle'){const i=instance.find(x=>x.id===p.id);i.enabled=p.enabled;}
    if(op==='connector.test'){const i=instance.find(x=>x.id===p.id);i.state='healthy';i.last_tested=new Date().toISOString();i.last_result='Teste local concluído.';}
    if(op==='connector.remove'){instance.splice(instance.findIndex(x=>x.id===p.id),1);}
    if(op==='settings.save'){prefs.workspace_name=p.workspace_name;prefs.default_year=p.default_year;prefs.revision++;}
    if(op==='profile.export-file')return {ok:true,data:{exported:true}};
    if(op==='credential.challenge')return {ok:true,data:{status:'AVAILABLE'}};
    if(op==='vault.store'){credentials.push({id:'credential-'+(credentials.length+1),label:p.label,instance_id:p.instance_id,created_at:new Date().toISOString(),revoked:false});return {ok:true,data:{id:credentials[credentials.length-1].id}};}
    if(op==='vault.revoke'){const c=credentials.find(x=>x.id===p.id);if(c)c.revoked=true;return {ok:true,data:{revoked:true}};}
    if(op==='connector.configure'||op==='manifest.inspect-file'||op==='profile.import-file'||op==='profile.export-file')return {ok:true,data:{}};
    return {ok:true,data:bootstrap()};
  }catch{return {ok:false,error:'Operação de teste inválida.'}}}};
  if(app)app.stop(); app=null;
})();`;

test.beforeEach(async ({ page }) => { await page.addInitScript(windowMocks); await page.goto('/'); });

async function expectAccessible(page: import('@playwright/test').Page) {
  const scan = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  if (scan.violations.length) console.log(JSON.stringify(scan.violations.map(item => ({ id: item.id, nodes: item.nodes.map(node => ({ target: node.target, summary: node.failureSummary })) }))));
  expect(scan.violations.map(item => ({ id: item.id, targets: item.nodes.map(node => node.target) }))).toEqual([]);
}

test('conclui onboarding sintético e confere saldos sem chamar fontes externas', async ({ page }) => {
  await expectAccessible(page);
  await page.getByLabel('Nome do espaço').fill('Equipe contábil');
  await page.getByLabel('Exercício inicial').fill(String(new Date().getFullYear()));
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByText('Demonstração sintética', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Concluir configuração' }).click();
  await expect(page.getByRole('heading', { name: 'Visão geral' })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Conferir demonstração' }).click();
  await expect(page.getByText('Exemplo sintético conferido.', { exact: true })).toBeVisible();
  await expect(page.getByText('Nenhum serviço externo')).toHaveCount(0);
  await page.screenshot({ path: 'test-results/dashboard-desktop.png', fullPage: true });
});

test('instala, testa, desabilita e remove conexão demonstrativa', async ({ page }) => {
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configuração' }).click();
  await page.getByRole('button', { name: 'Conectar fonte' }).click();
  await page.getByRole('tab', { name: /Catálogo/ }).click();
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Adicionar', exact: true }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Adicionar conexão' }).click();
  await page.getByRole('button', { name: 'Testar conexão' }).click();
  await expect(page.getByText('Teste aprovado')).toBeVisible();
  await expectAccessible(page);
  await page.getByRole('checkbox', { name: 'Habilitar Contabilidade demonstrativa' }).click({ force: true });
  await expect(page.getByRole('article').filter({hasText:'Contabilidade demonstrativa'})).toHaveCount(0);
  await page.getByRole('button',{name:/Desabilitadas/}).click();
  await page.getByRole('button', { name: 'Remover Contabilidade demonstrativa' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Remover conexão' }).click();
  await expect(page.getByText('Minhas conexões vazia')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Suas fontes começam aqui' })).toBeVisible();
});

test('conecta ao Alterdata com servidor, usuario e senha; deixa detalhes tecnicos recolhidos', async ({ page }) => {
  await page.clock.install();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configura\u00e7\u00e3o' }).click();
  await page.getByRole('button', { name: 'Conectar fonte' }).click();
  await page.getByRole('tab', { name: /Cat\u00e1logo/ }).click();
  const alterdata = page.getByRole('article').filter({ hasText: 'Alterdata PostgreSQL' });
  await alterdata.getByRole('button', { name: 'Adicionar' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByLabel('Servidor ou IP')).toBeVisible();
  await expect(dialog.getByLabel('Usu\u00e1rio')).toBeVisible();
  await expect(dialog.getByLabel('Senha')).toBeVisible();
  await expect(dialog.getByLabel(/Nome do banco/)).toHaveCount(0);
  await dialog.getByLabel('Servidor ou IP').fill('192.0.2.10');
  await dialog.getByLabel('Usu\u00e1rio').fill('DEMO_READER');
  await dialog.getByLabel('Senha').fill('synthetic-password');
  await expectAccessible(page);
  await dialog.getByRole('button', { name: 'Conectar e localizar bancos' }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole('button',{name:/Detalhes de/}).first().click();
  await expect(page.getByRole('dialog')).toHaveClass(/integration-drawer/);await expectAccessible(page);
  await expect(page.getByLabel('Credencial no Cofre')).toHaveValue('credential-1');
  await expect(page.getByLabel('Credencial no Cofre').locator('option:checked')).toHaveText('Senha PostgreSQL');
  await page.getByRole('button',{name:'Fechar detalhes',exact:true}).click();
  await page.getByRole('button', { name: 'Empresas e fontes' }).click();
  await expect(page.getByLabel('Exibir empresas')).toHaveValue('active');
  await expect(page.getByLabel('Empresa do Alterdata')).toBeDisabled();
  await page.getByLabel('Exibir empresas').selectOption('all');
  await page.getByLabel('Empresa do Alterdata').selectOption('42');
  await expect(page.getByText('accounting.entries00042')).toBeVisible();
  await page.getByText('Categoria revisada', { exact: true }).click();
  await expect(page.getByText('X: Tipo documentado', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Consultar contagens e periodos' })).toBeDisabled();
  await page.getByRole('button', { name: 'Atualizar atividade', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: '1 empresas confirmadas ativas' })).toBeVisible();
  await page.getByLabel('Exibir empresas').selectOption('active');
  await expect(page.getByLabel('Empresa do Alterdata').locator('option')).toHaveCount(2);
  await expect(page.getByLabel('Empresa do Alterdata').locator('option').filter({ hasText: /Empresa inativa|Empresa vencida/ })).toHaveCount(0);
  await page.getByLabel('Buscar empresa').fill('inativa');
  await expect(page.getByLabel('Empresa do Alterdata')).toBeDisabled();
  await page.getByLabel('Buscar empresa').fill('');
  await expect(page.getByLabel('Credencial no Cofre').locator('option').filter({ hasText: 'Provider OAuth' })).toHaveCount(0);
  await page.getByLabel('Empresa do Alterdata').selectOption('42');
  await expect(page.getByText(/Atividade confirmada pelo provedor/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Consultar contagens e periodos' })).toBeEnabled();
  await page.getByRole('button', { name: 'Consultar contagens e periodos' }).click();
  const summary = page.getByRole('region', { name: 'Resumo das fontes consultadas' });
  await expect(summary.getByText('Revisar lacunas', { exact: true })).toBeVisible();
  await expect(summary.getByText('Código Z sem classificação confirmada: 1', { exact: true })).toBeVisible();
  await expect(summary.getByText('Referências sem cadastro: 1. Sem identificador: 0.', { exact: true })).toBeVisible();
  await expect(summary.locator('pre')).toBeHidden();
  await expectAccessible(page);
  await page.clock.fastForward(901000);
  await expect(page.getByLabel('Empresa do Alterdata')).toBeDisabled();
  await expect(page.getByText(/A confirmação de atividade venceu/)).toBeVisible();
});

test('pasta usa seleção nativa e só prepara documentos para empresa ativa', async ({ page }) => {
  await page.clock.install();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configuração' }).click();
  await page.getByRole('button', { name: 'Conectar fonte' }).click();
  await page.getByRole('tab', { name: /Catálogo/ }).click();
  await page.getByRole('article').filter({ hasText: 'Alterdata PostgreSQL' }).getByRole('button', { name: 'Adicionar' }).click();
  const connection = page.getByRole('dialog');
  await connection.getByLabel('Servidor ou IP').fill('192.0.2.10');
  await connection.getByLabel('Usuário').fill('DEMO_READER');
  await connection.getByLabel('Senha').fill('synthetic-password');
  await connection.getByRole('button', { name: 'Conectar e localizar bancos' }).click();
  await page.getByRole('button', { name: 'Documentos', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Escolha onde seus documentos ficam' })).toBeVisible();
  await page.getByRole('button',{name:'Gerenciar fontes'}).click();
  await page.getByRole('button', { name: 'Adicionar pasta', exact: true }).click();
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Escolher pasta no computador' }).click();
  await page.getByRole('button',{name:'Documentos',exact:true}).click();
  await page.getByLabel('Pasta de documentos').selectOption('repository-test');
  await expect(page.getByRole('button', { name: 'Preparar relatorio.pdf' })).toBeDisabled();
  await page.getByRole('button', { name: 'Atualizar atividade das empresas' }).click();
  await page.getByLabel('Empresa do documento').selectOption('42');
  await page.getByRole('button', { name: 'Preparar relatorio.pdf' }).click();
  await page.getByRole('button', { name: 'Executar preparação' }).click();
  await page.getByRole('tab',{name:/^Preparados/}).click();
  await expect(page.getByRole('heading', { name: 'Documentos preparados' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Aguardando conferência', exact: true })).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: 'test-results/documents-desktop.png', fullPage: true });
  await page.clock.fastForward(901000);
  await expect(page.getByRole('button', { name: 'Preparar relatorio.pdf' })).toBeDisabled();
});

test('preparação usa totais reais, paginação e abas; fontes desabilitadas ficam fora da lista',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    (window as unknown as Record<string,unknown>).__repositoryFixture=[{id:'old',label:'Pasta antiga',provider:'filesystem',enabled:false},{id:'active',label:'Pasta ativa',provider:'filesystem',enabled:true,access_mode:'input'}];
    (window as unknown as Record<string,unknown>).__preparationFixture={jobs:Array.from({length:160},(_,i)=>({id:`j${i}`,resource_id:`arquivo-${i}.pdf`,repository_label:'Pasta ativa',company_code:'42',state:i<137?'succeeded':i===138?'blocked':'queued',attempts:0,error_code:null})),documents:Array.from({length:135},(_,i)=>({id:`d${i}`,name:`documento-${i}.pdf`,company_code:'42',source_count:1,identity_state:'unverified'}))};
  });
  await page.getByRole('button',{name:'Integrações',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Pasta ativa',exact:true})).toBeVisible();await expect(page.getByRole('heading',{name:'Pasta antiga'})).toHaveCount(0);
  await page.getByRole('button',{name:'Documentos',exact:true}).click();
  await expect(page.getByRole('button',{name:'Adicionar pasta',exact:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'Adicionar Microsoft 365'})).toHaveCount(0);
  const prep=page.getByRole('region',{name:'Preparação de documentos'});
  await expect(prep).toContainText('23/160');await expect(prep).toContainText('137/160');await expect(prep).toContainText('86%');
  await expect(prep.getByRole('progressbar')).toHaveAttribute('value','137');await expect(prep.getByRole('progressbar')).toHaveAttribute('max','160');
  await expect(prep.getByRole('row')).toHaveCount(11);await prep.getByRole('button',{name:'Próxima página',exact:true}).click();await expect(prep).toContainText('11–20 de 23');
  await prep.getByRole('button',{name:'Próxima página',exact:true}).click();await expect(prep.getByRole('row')).toHaveCount(4);await expect(prep).toContainText('21–23 de 23');
  await prep.getByRole('tab',{name:/^Preparados/}).click();await expect(prep.getByRole('row')).toHaveCount(11);await expect(prep).toContainText('1–10 de 135');
  await prep.getByRole('button',{name:'Próxima página',exact:true}).click();await expect(prep).toContainText('11–20 de 135');await expectAccessible(page);
  await page.screenshot({path:'test-results/documents-compact-desktop.png',fullPage:true});
  await prep.getByRole('tab',{name:/^Preparados/}).focus();await page.keyboard.press('ArrowLeft');await expect(prep.getByRole('tab',{name:/^Fila/})).toBeFocused();
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);await page.screenshot({path:'test-results/documents-compact-mobile.png',fullPage:true});
});

test('fiscal exige empresa ativa e permite mapear planilha protegida sem declarar cobertura completa',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Conectar fonte'}).click();
  await page.getByRole('tab',{name:/Catálogo/}).click();
  await page.getByRole('article').filter({hasText:'Alterdata PostgreSQL'}).getByRole('button',{name:'Adicionar'}).click();
  const connection=page.getByRole('dialog');
  await connection.getByLabel('Servidor ou IP').fill('192.0.2.10');
  await connection.getByLabel('Usuário').fill('DEMO_READER');
  await connection.getByLabel('Senha').fill('synthetic-password');
  await connection.getByRole('button',{name:'Conectar e localizar bancos'}).click();
  await page.getByRole('button',{name:'Documentos fiscais',exact:true}).click();
  await expect(page.getByRole('button',{name:'Vincular certificado A1'})).toBeDisabled();
  await page.getByRole('button',{name:'Atualizar empresas ativas'}).click();
  await page.getByLabel('Empresa da consulta fiscal').selectOption('42');
  await expect(page.getByRole('cell',{name:'3'.repeat(44),exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Próxima página de documentos',exact:true}).click();
  await expect(page.getByRole('cell',{name:'4'.repeat(44),exact:true})).toBeVisible();
  await expect(page.getByRole('cell',{name:/90\.071\.992\.547\.409,91/})).toBeVisible();
  await expect(page.getByRole('button',{name:'Próxima página de documentos',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'Página anterior de documentos',exact:true}).click();
  await expect(page.getByRole('cell',{name:'3'.repeat(44),exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Consultar próximo lote'})).toBeDisabled();
  await expect(page.getByText(/Cobertura do período: ainda não comprovada/)).toBeVisible();
  await page.getByRole('button',{name:'Vincular certificado A1'}).click();
  await page.getByRole('checkbox',{name:'Buscar a senha do certificado em uma planilha'}).check();
  await expect(page.getByLabel('Senha de abertura da planilha (se houver)')).toHaveAttribute('type','password');
  await expectAccessible(page);
  await page.getByRole('button',{name:'Cancelar',exact:true}).click();
  await page.screenshot({path:'test-results/fiscal-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await expectAccessible(page);
});

test('configura Microsoft 365 com IDs públicos e escolhe a pasta sem informar IDs do Graph',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Integrações',exact:true}).click();
  await page.getByRole('button',{name:'Adicionar Microsoft 365'}).click();
  const dialog=page.getByRole('dialog');
  await expectAccessible(page);
  await expect(dialog.getByRole('button',{name:'Salvar e entrar na Microsoft'})).toBeDisabled();
  await dialog.getByLabel('ID do aplicativo do Pari').fill('20000000-0000-4000-8000-000000000002');
  await expect(dialog.locator('input[type="password"]')).toHaveCount(0);
  await dialog.getByRole('button',{name:'Salvar e entrar na Microsoft'}).click();
  await page.getByRole('button',{name:'Detalhes de Documentos Microsoft 365'}).click();
  await page.getByRole('button',{name:'Escolher biblioteca e pasta'}).click();
  await page.getByRole('button',{name:'Abrir Biblioteca sintética'}).click();
  await page.getByRole('button',{name:'Abrir Clientes sintéticos'}).click();
  await page.getByRole('button',{name:'Usar esta pasta'}).click();
  await expect(page.getByText(/Pasta selecionada/)).toBeVisible();
  await page.getByRole('button',{name:'Documentos',exact:true}).click();
  await expect(page.getByLabel('Pasta de documentos').locator('option')).toHaveCount(2);
  await expect(page.getByRole('heading',{name:'OneDrive e SharePoint'})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Entregar pacotes'})).toHaveCount(0);
  await page.getByRole('button',{name:'Entregas',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'Entregas'})).toContainText('Entregar pacotes');
});

test('cofre mostra apenas referencias ativas e fica vazio apos revogar a ultima', async ({ page }) => {
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configuração' }).click();
  await page.getByRole('button', { name: 'Conectar fonte' }).click();
  await page.getByRole('tab', { name: 'Catálogo' }).click();
  await page.getByRole('button', { name: 'Adicionar', exact: true }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Adicionar conexão' }).click();
  await page.getByRole('button', { name: 'Cofre de credenciais' }).click();
  for (const label of ['Referencia antiga', 'Referencia vigente']) {
    await page.getByRole('button', { name: 'Adicionar credencial' }).click();
    await page.getByLabel('Nome da credencial').fill(label);
    await page.getByLabel('Valor da credencial').fill('synthetic-secret');
    await page.getByRole('button', { name: 'Salvar no cofre' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
  await page.getByRole('row').filter({ hasText: 'Referencia antiga' }).getByRole('button', { name: 'Revogar', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Revogar credencial' }).click();
  await expect(page.getByRole('cell').filter({ hasText: 'Referencia antiga' })).toHaveCount(0);
  await expect(page.getByRole('cell').filter({ hasText: 'Referencia vigente' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Revogada', exact: true })).toHaveCount(0);
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Revogar', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Revogar credencial' }).click();
  await expect(page.getByRole('heading', { name: 'Nenhuma credencial ativa' })).toBeVisible();
});

test('preserva navegação, configurações e interface responsiva no celular', async ({ page }) => {
  await expectAccessible(page);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configuração' }).click();
  await page.getByRole('button', { name: 'Configurações' }).click();
  await page.getByLabel('Nome do espaço').fill('Escritório local');
  await page.getByRole('button', { name: 'Salvar preferências' }).click();
  await expect(page.getByRole('heading', { name: 'Configurações' })).toBeVisible();
  await expectAccessible(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Abrir navegação' }).click();
  await page.getByRole('button', { name: 'Integrações' }).click();
  await expect(page.getByRole('heading', { name: 'Integrações' })).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: 'test-results/connectors-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Abrir navegação' }).click();
  await page.getByRole('button', { name: 'Cofre de credenciais' }).click();
  await expectAccessible(page);
});


test('conciliação prioriza automação, sem formulário permanente, com lista acessível',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Continuar'}).click();
  await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Conciliações',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Nova automação'})).toBeDisabled();
  await expect(page.getByLabel('Anos da conciliação')).toHaveCount(0);
  await expectAccessible(page);
  await page.setViewportSize({width:390,height:844});
  await expectAccessible(page);
  await expect(page.getByRole('heading',{name:'Acompanhe sua conciliação, etapa por etapa'})).toBeVisible();
});

test('canvas mostra estados reais e abre detalhes por teclado sem declarar conciliação vazia',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    const r={id:'synthetic-workflow',company_name:'Empresa sintética',state:'needs_attention',revision:1,request:{source_instance_id:'source',company_code:'42',years:[2024,2025]}};
    const n=(id:string,kind:string,label:string,state:string,x:number,deps:string[],message:string)=>({id,kind,label,state,x,y:100,dependencies:deps,source_id:null,message,next_allowed:null,progress:{}});
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[n('scope','scope','Empresa e autorização','succeeded',0,[],'Atividade confirmada.'),n('engine','engine','Conferir evidências','succeeded',320,['scope'],'Processamento encerrado.'),n('validate','validation','Validar conciliação','needs_attention',640,['engine'],'Aguardando documentos. Conciliação ainda não concluída.')],events:[]};
  });
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'Aguardando dados ou revisão'})).toBeVisible();
  await expect(page.getByLabel('Anos da conciliação')).toHaveCount(0);
  await expect(page.locator('.react-flow__node')).toHaveCount(3);
  await expectAccessible(page);
  await page.locator('.react-flow__node[data-id="validate"]').focus();await page.keyboard.press('Enter');
  await expect(page.getByRole('complementary',{name:'Detalhes: Validar conciliação'})).toBeVisible();
  await expectAccessible(page);await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Lista',exact:true}).click();
  await expect(page.getByRole('button',{name:/Validar conciliação/})).toBeVisible();
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);
  await page.getByRole('button',{name:/Validar conciliação/}).click();await expectAccessible(page);
});

test('pipeline anima somente atividade real e respeita redução de movimento',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    const r={id:'visual',company_name:'Horizonte Serviços',state:'running',revision:8,request:{source_instance_id:'source',company_code:'42',years:[2025,2026]}};
    const n=(id:string,kind:string,label:string,state:string,x:number,y:number,deps:string[])=>({id,kind,label,state,x,y,dependencies:deps,source_id:null,message:'Consultando documentos autorizados.',next_allowed:null,progress:kind==='repository'?{documents:32}:{}});
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[n('scope','scope','Empresa e autorização','succeeded',0,120,[]),n('book','accounting','Alterdata','succeeded',300,0,['scope']),n('repo','repository','Documentos da rede','running',300,120,['scope']),n('nibo','financial','Nibo Contador','succeeded',300,240,['scope']),n('engine','engine','Conferir evidências','queued',600,120,['book','repo','nibo']),n('validate','validation','Validar conciliação','queued',900,120,['engine']),n('report','report','Relatório auditável','queued',1200,120,['validate'])],events:[]};
  });
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await expect(page.locator('.workflow-beam-pulse')).toHaveCount(2);
  await expect(page.locator('.workflow-beam-dot')).toHaveCount(6);
  const dot=page.locator('.workflow-beam-dot').first();
  const initial=await dot.evaluate(el=>{const m=(el as SVGGraphicsElement).getCTM();return `${m?.e},${m?.f}`;});
  await expect.poll(()=>dot.evaluate(el=>{const m=(el as SVGGraphicsElement).getCTM();return `${m?.e},${m?.f}`;})).not.toBe(initial);
  await expect(page.locator('.react-flow__edge-path').first()).toHaveCSS('stroke-dasharray','1px, 8px');
  await expect(page.locator('.topbar')).toHaveCount(0);
  await expect(page.locator('.workflow-heading')).toHaveCount(0);
  const viewport=await page.locator('.workflow-canvas').boundingBox();
  const screen=page.viewportSize()!;
  expect(viewport!.x).toBe(0);expect(viewport!.y).toBe(0);
  expect(viewport!.width).toBe(screen.width);expect(viewport!.height).toBe(screen.height);
  await expect(page.locator('.workflow-status-bar')).toContainText('32');await expectAccessible(page);
  await page.screenshot({path:'test-results/pipeline-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'Ocultar controles'}).click();
  await expect(page.getByRole('button',{name:'Expandir controles'})).toHaveAttribute('aria-expanded','false');
  await expect(page.getByRole('button',{name:'Pausar',exact:true})).toBeHidden();
  await expectAccessible(page);
  await page.getByRole('button',{name:'Recolher navegação',exact:true}).click();
  await page.getByRole('button',{name:'Abrir navegação',exact:true}).click();
  await expect(page.getByRole('navigation',{name:'Navegação principal'})).toBeVisible();
  await page.getByRole('button',{name:'Recolher navegação',exact:true}).click();
  await page.getByRole('button',{name:'Expandir controles'}).focus();await page.keyboard.press('Enter');
  await expect(page.getByRole('button',{name:'Pausar',exact:true})).toBeVisible();
  await page.emulateMedia({reducedMotion:'reduce'});
  await expect(page.locator('.workflow-beam-pulse')).toHaveCount(0);
  await page.evaluate(()=>{const v=(window as unknown as {__workflowFixture:{selected:{state:string}}}).__workflowFixture;v.selected.state='paused';(window as unknown as Record<string,unknown>).__workflowFixture=structuredClone(v);});
  await expect(page.locator('.workflow-beam-pulse')).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);
  await page.getByRole('button',{name:'Ocultar controles'}).click();
  await expect(page.getByRole('button',{name:'Expandir controles'})).toBeInViewport();
  await page.screenshot({path:'test-results/pipeline-mobile.png',fullPage:true});
});

test('lotes curtos mantêm pulsos e contorno da etapa até pausa ou expiração da atividade',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    const r={id:'short-units',company_name:'Horizonte Serviços',state:'running',revision:8,request:{source_instance_id:'source',company_code:'42',years:[2025]}};
    const n=(id:string,kind:string,state:string,x:number,deps:string[])=>({id,kind,label:id==='engine'?'Conferir evidências':id,state,x,y:100,dependencies:deps,source_id:null,message:'Checkpoint salvo; próximo lote.',next_allowed:null,progress:{}});
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[n('scope','scope','succeeded',0,[]),n('engine','engine','queued',320,['scope']),n('validate','validation','queued',640,['engine'])],events:[],activity:{node_id:'engine',phase:'between_units'}};
  });
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  const active=page.locator('.react-flow__node.is-active');
  await expect(active).toHaveCount(1);await expect(active).toHaveAttribute('data-id','engine');
  await expect(active).toHaveCSS('animation-name','none');
  await expect.poll(()=>active.evaluate(el=>getComputedStyle(el,'::before').animationName)).toBe('workflow-active-halo');
  const opacity=await active.evaluate(el=>getComputedStyle(el,'::before').opacity);
  await expect.poll(()=>active.evaluate(el=>getComputedStyle(el,'::before').opacity)).not.toBe(opacity);
  await expect(page.locator('.workflow-beam-dot')).toHaveCount(6);await expectAccessible(page);
  await page.screenshot({path:'test-results/live-stage-pulse.png',fullPage:true});
  await page.emulateMedia({reducedMotion:'reduce'});
  await expect(page.locator('.workflow-beam-dot')).toHaveCount(0);
  await expect.poll(()=>active.evaluate(el=>getComputedStyle(el,'::before').animationName)).toBe('none');
  await page.evaluate(()=>{const w=window as unknown as {__workflowFixture:{activity:unknown}};w.__workflowFixture.activity=null;w.__workflowFixture=structuredClone(w.__workflowFixture);});
  await expect(page.locator('.is-active')).toHaveCount(0);
});

for(const discoveryState of ['choose','not_found','incomplete','searching'])test(`descoberta de pasta ${discoveryState} apresenta confirmação contextual acessível`,async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(state=>{
    const r={id:'synthetic-search',company_name:'Horizonte Remoções',state:'needs_attention',revision:1,request:{source_instance_id:'source',company_code:'42',years:[2025]}};
    const candidates=state==='choose'?[{id:'a',name:'Horizonte Remoções Matriz',location:'Matriz',reasons:['Nome compatível com a empresa'],conflict:false},{id:'b',name:'Horizonte Remoções Filial',location:'Filial',reasons:['Nome compatível com a empresa'],conflict:false}]:[];
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[{id:'repo',kind:'repository',label:'Documentos da empresa',state:'needs_attention',x:0,y:100,dependencies:[],source_id:'repository',message:'Confirme a localização.',next_allowed:null,progress:{},discovery:{id:'search',state,decision_pending:false,pages:2,folders:3,documents:0,errors:state==='incomplete'?['Uma parte da fonte não pôde ser pesquisada.']:[],candidates}}],events:[]};
  },discoveryState);
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  if(discoveryState==='searching')await page.locator('.react-flow__node[data-id="repo"]').click();
  else {await page.getByRole('button',{name:/Notificações: 1/}).click();await page.getByRole('region',{name:'Notificações de confirmação'}).getByRole('button',{name:/Documentos da empresa/}).click();}
  const panel=page.getByRole('region',{name:'Localização da pasta da empresa'});
  await expect(panel).toBeVisible();await expect(panel.locator('.discovery-context')).toContainText('Horizonte Remoções');await expect(panel.locator('.discovery-context')).toContainText('Documentos da empresa');await expectAccessible(page);
  if(discoveryState==='choose'){
    await expect(panel.getByRole('button',{name:'Usar pastas selecionadas'})).toBeDisabled();
    await panel.getByRole('checkbox',{name:/Horizonte Remoções Matriz/}).check();
    await panel.getByRole('button',{name:'Usar pastas selecionadas'}).click();
    await expect.poll(()=>page.evaluate(()=>(window as unknown as {__folderDecision:{action:string}}).__folderDecision?.action)).toBe('select');
  }else if(['not_found','searching'].includes(discoveryState)){
    await expect(panel.getByRole('button',{name:'Confirmar ausência nesta fonte'})).toBeDisabled();
    await panel.getByRole('checkbox',{name:/Confirmo: Horizonte/}).check();
    await panel.getByRole('button',{name:'Confirmar ausência nesta fonte'}).click();
    await expect.poll(()=>page.evaluate(()=>(window as unknown as {__folderDecision:{action:string}}).__folderDecision?.action)).toBe('absent');
  }else await expect(panel.getByRole('button',{name:'Confirmar ausência nesta fonte'})).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);
});

test('sino avisa novas confirmações sem repetir a cada consulta e abre a fonte correta',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    const r={id:'notifications',company_name:'Horizonte Serviços',state:'needs_attention',revision:1,request:{source_instance_id:'source',company_code:'42',years:[2025]}};
    const n={id:'google',kind:'repository',label:'Google Drive',state:'needs_attention',x:0,y:100,dependencies:[],source_id:'repository',message:'Confirme a localização.',next_allowed:null,progress:{},discovery:{id:'search-google',state:'not_found',decision_pending:false,pages:2,folders:3,documents:0,errors:[],candidates:[]}};
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[n],events:[]};
  });
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  const bell=page.getByRole('button',{name:/Notificações: 1 confirmação pendente/});
  const announcement=page.locator('.workflow-notification-announcement');
  await expect(announcement).toContainText('Nova confirmação pendente');
  const flow=await page.getByRole('button',{name:'Fluxo',exact:true}).boundingBox();const box=await bell.boundingBox();
  expect(Math.abs(box!.y-flow!.y)).toBeLessThan(5);expect(flow!.x-box!.x-box!.width).toBeLessThan(20);
  await page.getByRole('button',{name:'Dispensar notificação'}).click();
  await page.waitForTimeout(1800);await expect(announcement).toBeEmpty();
  await page.evaluate(()=>{const w=window as unknown as {__workflowFixture:{nodes:Record<string,unknown>[]}};const n=w.__workflowFixture.nodes[0];w.__workflowFixture.nodes.push({...n,id:'net',label:'Pasta de rede',discovery:{...(n.discovery as object),id:'search-net'}});w.__workflowFixture=structuredClone(w.__workflowFixture);});
  await expect(page.getByRole('button',{name:/Notificações: 2 confirmações pendentes/})).toBeVisible();
  await expect(announcement).toContainText('Nova confirmação pendente');
  await page.getByRole('button',{name:/Notificações: 2/}).click();
  const panel=page.getByRole('region',{name:'Notificações de confirmação'});
  await expect(panel).toContainText('Horizonte Serviços');await expect(panel.getByRole('button')).toHaveCount(2);await expectAccessible(page);
  await panel.getByRole('button',{name:/Pasta de rede/}).focus();await page.keyboard.press('Escape');await expect(panel).not.toBeVisible();
  await page.getByRole('button',{name:/Notificações: 2/}).click();await panel.getByRole('button',{name:/Pasta de rede/}).click();
  await expect(page.getByRole('complementary',{name:'Detalhes: Pasta de rede'})).toBeVisible();await expect(panel).not.toBeVisible();
  await page.evaluate(()=>{const w=window as unknown as {__workflowFixture:{nodes:{discovery:{state:string}}[]}};w.__workflowFixture.nodes.forEach(n=>n.discovery.state='absent');w.__workflowFixture=structuredClone(w.__workflowFixture);});
  await page.getByRole('button',{name:/Notificações: 0/}).click();await expect(panel).toContainText('Nenhuma confirmação pendente.');
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);await page.screenshot({path:'test-results/notification-panel-mobile.png'});
});

for(const mode of ['parallel','sequential'] as const)test(`Fase 0 ${mode} mostra progresso por fonte e confirmação suspensa`,async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(mode=>{
    const r={id:'survey',company_name:'Horizonte Serviços',state:'needs_attention',revision:1,request:{source_instance_id:'source',company_code:'42',years:[2025],survey_mode:mode,process_version:2}};
    const n=(id:string,kind:string,label:string,state:string,x:number,y:number,deps:string[])=>({id,kind,label,state,x,y,dependencies:deps,source_id:id,message:'Levantamento desta fonte.',next_allowed:null,progress:{}});
    const nodes=[n('scope','scope','Empresa e autorização','succeeded',0,230,[]),n('book','accounting','BD Alterdata','blocked',320,0,['scope']),{...n('google','repository','Google Drive','needs_attention',320,145,['scope']),discovery:{id:'search',state:'not_found',decision_pending:false,pages:2,folders:3,documents:0,errors:[],candidates:[]}},n('net','repository','Rede','succeeded',320,290,['scope']),n('inventory','inventory','Mapeamento e inventário','queued',660,230,['book','google','net'])];
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes,events:[],activities:[],survey:{version:2,mode,completed:1,total:3,percent:33,complete:false,sources:nodes.filter(n=>['book','google','net'].includes(n.id)).map((n,i)=>({id:n.id,name:n.label,kind:n.kind,state:n.state,complete:n.id==='net',order:i+1})),phases:['Levantamento de fontes','Mapeamento e inventário','Padrões e escrituração existente','Extratos e normalização','Comparação e classificação','Consolidação e controles de liberação','Entrega e publicação'].map((title,number)=>({number,title,state:number===0?'needs_attention':'queued',node_id:number===1?'inventory':null}))}};
  },mode);
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await expect(page.getByRole('navigation',{name:'Fases da conciliação'})).toHaveCount(0);
  await expect(page.getByRole('group',{name:'Progresso das etapas'})).toContainText('33%');await expectAccessible(page);
  await expect(page.locator('.survey-queue')).toHaveCount(0);
  await expect(page.locator('.react-flow__node')).toHaveCount(4);
  await expect(page.locator('.react-flow__edge')).toHaveCount(3);
  const book=await page.locator('.react-flow__node[data-id="book"]').boundingBox();const google=await page.locator('.react-flow__node[data-id="google"]').boundingBox();
  if(mode==='parallel'){expect(Math.abs(book!.x-google!.x)).toBeLessThan(2);expect(google!.y).toBeGreaterThan(book!.y);}else expect(google!.x).toBeGreaterThan(book!.x);
  await page.screenshot({path:`test-results/source-balloons-${mode}.png`,fullPage:true});
  await expect(page.locator('.react-flow__node.is-error')).toHaveCount(1);await expect(page.locator('.react-flow__node.is-warning')).toHaveCount(1);
  await page.locator('.react-flow__node[data-id="google"]').click();
  const card=page.getByRole('dialog',{name:'Confirmar informação'});
  await expect(card).toContainText('Não foram identificados dados');await expect(card).toContainText('Horizonte Serviços');await expect(card).toContainText('Google Drive');
  await expect(card.getByRole('checkbox')).toHaveCount(0);await expect(card.getByRole('button',{name:'Mapear documentos'})).toBeVisible();await expectAccessible(page);
  await page.screenshot({path:`test-results/survey-${mode}.png`,fullPage:true});
  if(mode==='parallel'){
    await card.getByRole('button',{name:'Mapear documentos'}).click();
    const mapping=page.getByRole('dialog',{name:'Mapear documentos'});
    await expect(mapping).toContainText('A empresa e a fonte já estão selecionadas.');
    await expect(mapping.getByRole('button',{name:'Usar esta pasta da empresa'})).toBeDisabled();
    await mapping.getByRole('checkbox',{name:/Esta pasta principal é exclusiva/}).check();
    await expectAccessible(page);await mapping.getByRole('button',{name:'Usar esta pasta da empresa'}).click();
    await expect(mapping).toHaveCount(0);
    expect(await page.evaluate(()=>(window as unknown as {__folderMap:unknown}).__folderMap)).toEqual({id:'survey',node_id:'google',search_id:'search',folder_id:'',allow_root:true});
    await page.locator('.react-flow__node[data-id="google"]').click();
  }
  await card.getByRole('button',{name:'Confirmar informação',exact:true}).click();
  await expect(card).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>(window as unknown as {__folderDecision:{action:string;node_id:string}}).__folderDecision)).toEqual({id:'survey',node_id:'google',search_id:'search',action:'absent',candidate_ids:[]});
  await page.getByRole('button',{name:'Lista',exact:true}).click();
  const report=page.getByRole('region',{name:'Relatório do levantamento'});await expect(report.getByRole('row')).toHaveCount(4);
  await report.getByRole('button',{name:'Concluídas',exact:true}).click();await expect(report.getByRole('row')).toHaveCount(2);await expect(report.getByRole('cell',{name:'Rede',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Fluxo',exact:true}).click();
  await page.setViewportSize({width:390,height:844});await expectAccessible(page);
});

test('fontes simultâneas têm ligações independentes e pontos móveis durante a atividade real',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.evaluate(()=>{
    const r={id:'parallel-live',company_name:'Horizonte Serviços',state:'running',revision:1,request:{source_instance_id:'source',company_code:'42',years:[2025],process_version:2}};
    const n=(id:string,kind:string,state:string)=>({id,kind,label:id,state,x:0,y:0,dependencies:id==='scope'?[]:['scope'],source_id:null,message:'Consultando fonte.',next_allowed:null,progress:{}});
    (window as unknown as Record<string,unknown>).__workflowFixture={runs:[r],selected:r,nodes:[n('scope','scope','succeeded'),n('drive','repository','running'),n('rede','repository','running')],events:[],activities:[{node_id:'drive',phase:'running'},{node_id:'rede',phase:'between_units'}],survey:{version:2,mode:'parallel',complete:false,completed:0,total:2,percent:0,sources:[{id:'drive',complete:false},{id:'rede',complete:false}],phases:[]}};
  });
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();
  await expect(page.locator('.react-flow__edge')).toHaveCount(2);await expect(page.locator('.workflow-beam-pulse')).toHaveCount(2);
  for(const edge of await page.locator('.react-flow__edge').all())expect(await edge.getAttribute('data-id')).toMatch(/^scope-/);
  const dot=page.locator('.workflow-beam-dot').first();
  const position=()=>dot.evaluate(el=>{const m=(el as SVGGraphicsElement).getCTM();return `${m?.e},${m?.f}`;});const initial=await position();await expect.poll(position).not.toBe(initial);
  await expect(page.locator('.react-flow__node.is-active')).toHaveCount(2);await expectAccessible(page);await page.screenshot({path:'test-results/brand-parallel-live.png'});
  await page.emulateMedia({reducedMotion:'reduce'});await expect(page.locator('.workflow-beam-pulse')).toHaveCount(0);
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.evaluate(()=>{const w=window as unknown as {__workflowFixture:{selected:{state:string}}};w.__workflowFixture.selected.state='paused';w.__workflowFixture=structuredClone(w.__workflowFixture);});
  await expect(page.locator('.workflow-beam-pulse')).toHaveCount(0);await expect(page.locator('.react-flow__edge')).toHaveCount(2);
});

test('paleta do mascote mantém superfícies e contraste nas sete telas',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  for(const name of ['Visão geral','Integrações','Documentos','Documentos fiscais','Cofre de credenciais','Configurações','Conciliações']){
    await page.getByRole('navigation',{name:'Navegação principal'}).getByRole('button',{name,exact:true}).click();
    await expect(page.locator('body')).toHaveCSS('background-color','rgb(8, 20, 38)');
    await expectAccessible(page);await page.screenshot({path:`test-results/brand-page-${name}.png`,fullPage:true});
  }
});

test('nova automação exige decisão SEFAZ e envia modo de levantamento',async({page})=>{
  await page.evaluate(async()=>{const w=window as unknown as {pari:{invoke:(op:string,p:Record<string,unknown>)=>Promise<unknown>}};await w.pari.invoke('connector.install',{connector_id:'alterdata.postgres',label:'Fonte sintética',sample_size:3});await w.pari.invoke('source.provider.refresh',{id:'instance-1'});});
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Conciliações',exact:true}).click();await page.getByRole('button',{name:'Nova automação'}).click();
  const card=page.getByRole('dialog',{name:'Nova automação de conciliação'});
  await card.getByLabel('Empresa para conciliar').selectOption('42');await card.getByLabel('Anos da conciliação').fill('2025');
  await expect(card.getByRole('button',{name:'Iniciar automação'})).toBeDisabled();
  await card.getByLabel('Modo de levantamento').selectOption('sequential');
  await card.getByRole('radio',{name:'Não consultar a SEFAZ nesta execução.'}).check();
  await expectAccessible(page);await card.getByRole('button',{name:'Iniciar automação'}).click();
  await expect.poll(()=>page.evaluate(()=>(window as unknown as {__workflowCreate:{survey_mode:string;fiscal_authorized:boolean}}).__workflowCreate?.survey_mode)).toBe('sequential');
  expect(await page.evaluate(()=>(window as unknown as {__workflowCreate:{fiscal_authorized:boolean}}).__workflowCreate.fiscal_authorized)).toBe(false);
});

test('menu de referência é único em todas as telas e recolhe com scroll, Escape e movimento reduzido',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  const menu=page.getByRole('navigation',{name:'Navegação principal'});
  for(const label of ['Conciliações','Integrações','Documentos','Documentos fiscais','Cofre de credenciais','Configurações','Visão geral']){
    await menu.getByRole('button',{name:label,exact:true}).click();
    await expect(menu).toHaveCount(1);await expect(menu.getByRole('button',{name:label,exact:true})).toHaveAttribute('aria-current','page');
    await expect(page.locator('.sidebar,.topbar')).toHaveCount(0);await expectAccessible(page);
  }
  await page.locator('main').evaluate(el=>{el.style.minHeight='2400px';el.focus();});
  await page.evaluate(()=>window.scrollTo(0,400));
  await expect(menu.getByRole('button',{name:'Abrir navegação'})).toHaveAttribute('aria-expanded','false');
  await expect(menu.getByRole('button',{name:'Integrações'})).toHaveCount(0);
  await page.evaluate(()=>window.scrollTo(0,100));
  await expect(menu.getByRole('button',{name:'Recolher navegação'})).toHaveAttribute('aria-expanded','true');
  await page.evaluate(()=>window.scrollTo(0,0));
  await menu.getByRole('button',{name:'Integrações'}).focus();await page.keyboard.press('Escape');
  const opener=menu.getByRole('button',{name:'Abrir navegação'});await expect(opener).toBeFocused();
  await page.keyboard.press('Enter');await expect(menu.getByRole('button',{name:'Integrações'})).toBeVisible();
  await page.screenshot({path:'test-results/navigation-desktop.png',fullPage:false});
  await page.setViewportSize({width:390,height:844});await expect(opener).toBeVisible();await opener.click();
  await expect(menu.getByRole('button',{name:'Documentos fiscais'})).toBeInViewport();await expectAccessible(page);
  const box=await menu.boundingBox();expect(box!.x).toBeGreaterThanOrEqual(0);expect(box!.x+box!.width).toBeLessThanOrEqual(390);
  await page.emulateMedia({reducedMotion:'reduce'});await expect(menu).toHaveCSS('animation-name','none');
  await page.screenshot({path:'test-results/navigation-mobile.png',fullPage:false});
  await menu.getByRole('button',{name:'Integrações',exact:true}).click();await expect(opener).toBeVisible();
  await expect(page.locator('main')).toBeFocused();
});

test('recolhimento manual do menu prevalece sobre retorno pendente da rolagem',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  const menu=page.getByRole('navigation',{name:'Navegação principal'});
  await page.locator('main').evaluate(el=>{el.style.minHeight='2400px';el.focus();});
  await page.evaluate(()=>window.scrollTo(0,400));
  const opener=menu.getByRole('button',{name:'Abrir navegação'});await expect(opener).toBeVisible();
  await opener.click();await menu.getByRole('button',{name:'Integrações'}).focus();await page.keyboard.press('Escape');
  await expect(opener).toBeFocused();
  // A later upward scroll must not override an explicit keyboard decision.
  await page.evaluate(()=>window.scrollTo(0,280));
  await expect.poll(()=>page.evaluate(()=>window.scrollY)).toBe(280);
  await page.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  await expect(opener).toBeFocused();await expect(opener).toHaveAttribute('aria-expanded','false');
  await expect(menu.getByRole('button',{name:'Integrações'})).toHaveCount(0);
});

test('formulários usam estrutura compartilhada com campos agrupados e rodapé responsivo',async({page})=>{
  await expect(page.locator('form')).toHaveClass(/pari-form/);
  await expect(page.locator('.onboarding-form')).toHaveCSS('background-color','rgb(17, 36, 73)');
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Configurações',exact:true}).click();
  await expect(page.locator('form')).toHaveClass(/pari-form/);
  await expect(page.locator('form .form-actions')).toHaveCSS('border-top-width','1px');
  await expectAccessible(page);await page.screenshot({path:'test-results/forms-settings.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  const fields=page.locator('form label');const first=await fields.nth(0).boundingBox();const second=await fields.nth(1).boundingBox();expect(second!.y).toBeGreaterThan(first!.y+first!.height);
  await expectAccessible(page);
});

test('detalhes avançados do Alterdata mantêm fundo e textos legíveis',async({page})=>{
  await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Continuar'}).click();await page.getByRole('button',{name:'Concluir configuração'}).click();
  await page.getByRole('button',{name:'Integrações',exact:true}).click();await page.getByRole('tab',{name:/Cat/}).click();
  await page.getByRole('article').filter({hasText:'Alterdata PostgreSQL'}).getByRole('button',{name:'Adicionar',exact:true}).click();
  const dialog=page.getByRole('dialog');await dialog.getByRole('button',{name:'Detalhes tecnicos'}).click();
  await expect(dialog.locator('.connector-advanced')).toHaveCSS('background-color','rgb(12, 29, 56)');await expectAccessible(page);
  await page.screenshot({path:'test-results/alterdata-advanced-contrast.png',fullPage:true});
});

test('Nibo Contador connects by OAuth without token or company identifier fields', async ({ page }) => {
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Concluir configura\u00e7\u00e3o' }).click();
  await page.getByRole('button', { name: 'Conectar fonte' }).click();
  await page.getByRole('tab', { name: /Cat\u00e1logo/ }).click();
  await page.getByRole('article').filter({ hasText: 'Nibo Contador (MCP)' }).getByRole('button', { name: 'Adicionar', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByLabel('Endere\u00e7o MCP oficial')).toHaveValue('https://mcp-contador.nibo.com.br/mcp');
  await expect(dialog.getByLabel(/Identificador da empresa/)).toHaveCount(0);
  await expect(dialog.locator('input[type=password]')).toHaveCount(0);
  await expectAccessible(page);
  await dialog.getByRole('button', { name: 'Conectar minha conta Nibo' }).click();
  await expect(page.getByText('Aguardando autoriza\u00e7\u00e3o', { exact: true })).toBeVisible();
  await expectAccessible(page);
});
