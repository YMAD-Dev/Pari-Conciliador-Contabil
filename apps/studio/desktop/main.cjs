const { app, BrowserWindow, ipcMain, dialog, safeStorage, session, Menu, shell } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { NativeVault } = require('./vault.cjs');
const { NiboMcp } = require('./nibo-mcp.cjs');
const { NiboHostTransport } = require('./nibo-transport.cjs');
const { EngineBridge } = require('./bridge.cjs');
const { EligibilityHost } = require('./eligibility.cjs');
const { Microsoft365Repositories } = require('./microsoft365-repositories.cjs');
const { FiscalHost } = require('./fiscal.cjs');
const { importEvidence, exportReport } = require('./accounting.cjs');
const {NiboWorkflow}=require('./nibo-workflow.cjs');
const {AiProvider}=require('./ai-provider.cjs');

app.setName('Pari');
const developmentArgument = name => !app.isPackaged ? process.argv.find(arg => arg.startsWith(`--${name}=`))?.slice(name.length + 3) : undefined;
const testDirectory = developmentArgument('test-data-dir');
const localBase = process.env.LOCALAPPDATA || app.getPath('appData');
const dataDirectory = testDirectory ? path.resolve(testDirectory) : path.join(localBase, 'Pari', 'Studio');
app.setPath('userData', dataDirectory);
app.setPath('sessionData', path.join(dataDirectory, 'Chromium'));
app.setAppUserModelId('org.pari.studio');
if (process.platform === 'win32') app.commandLine.appendSwitch('disable-features', 'WidgetLayering');

const backendOperations = new Set(['setup.save', 'settings.save', 'demo.load', 'demo.clear', 'demo.validate',
  'fiscal.queue','fiscal.snapshot','fiscal.cursor.adopt',
  'source.companies', 'source.context', 'connector.install', 'connector.toggle', 'connector.configure', 'connector.remove', 'connector.test',
  'repository.list','repository.browse','repository.document.queue','repository.queue.list','repository.documents','repository.preparation','repository.job.retry',
  'repository.output.packages','repository.output.review','repository.output.queue','repository.output.jobs','repository.output.retry',
  'repository.mapping.list','repository.mapping.save','repository.index.queue','repository.index.jobs','repository.index.resources','repository.index.resume']);
let engine;
let vault;
let mainWindow;
let niboMcp;
let eligibilityHost;
let microsoft365;
let fiscal;
let niboWorkflow;
let aiProvider;
let assistantActivity;
function stopAssistantActivity(){if(assistantActivity)clearInterval(assistantActivity.timer);assistantActivity=null;}
async function watchAssistantActivity(id){
  if(typeof id!=='string'||!/^[a-f0-9-]{36}$/.test(id))throw Error('Sessão inválida.');
  await engine.request('ai.snapshot',{id});stopAssistantActivity();
  const subscription={id,sequence:0,state:'',loading:false,timer:null};assistantActivity=subscription;
  const publish=async()=>{
    if(subscription.loading||assistantActivity!==subscription||!mainWindow||mainWindow.isDestroyed())return;
    subscription.loading=true;
    try{
      const view=await engine.request('ai.snapshot',{id});if(assistantActivity!==subscription)return;
      const activity=view.activity;if(!activity)return;
      const events=activity.events.filter(e=>e.sequence>subscription.sequence);
      if(events.length||activity.state!==subscription.state){
        subscription.sequence=Math.max(subscription.sequence,...events.map(e=>e.sequence));subscription.state=activity.state;
        mainWindow.webContents.send('pari:assistant-activity',{session_id:id,activity:{...activity,events},sequence:subscription.sequence});
      }
    }catch{}finally{subscription.loading=false;}
  };
  subscription.timer=setInterval(publish,1000);subscription.timer.unref();void publish();return {subscribed:true};
}
let quitting = false;
let queue = Promise.resolve();

function keysMatch(value, expected) {
  return value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).sort().join('|') === [...expected].sort().join('|');
}

async function readSelectedJson() {
  const result = await dialog.showOpenDialog(mainWindow, { title: 'Selecionar arquivo JSON', properties: ['openFile'], filters: [{ name: 'JSON', extensions: ['json'] }] });
  if (result.canceled || result.filePaths.length !== 1) return null;
  const selected = result.filePaths[0];
  const stat = await fs.lstat(selected);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 256 * 1024) throw new Error('Selecione um arquivo JSON de até 256 KiB.');
  return JSON.parse(await fs.readFile(selected, 'utf8'));
}

async function handle(operation, payload) {
  if(operation==='ai.activity.subscribe'&&keysMatch(payload,['id']))return watchAssistantActivity(payload.id);
  if(operation==='ai.activity.unsubscribe'&&keysMatch(payload,['id'])){if(assistantActivity?.id===payload.id)stopAssistantActivity();return {unsubscribed:true};}
  if(operation==='ai.provider.status'&&keysMatch(payload,[]))return aiProvider.status();
  if(operation==='ai.provider.configure')return aiProvider.configure(payload);
  if(operation==='ai.message')return aiProvider.send(payload);
  if(operation==='ai.interpret.cancel')return aiProvider.cancel(payload);
  if(['ai.session.create','ai.snapshot','ai.approve','ai.cancel'].includes(operation))return engine.request(operation,payload);
  if(operation==='ai.mcp.config'&&keysMatch(payload,[]))return app.isPackaged?
    {command:path.join(process.resourcesPath,'engine','pari-engine.exe'),args:['--data-dir',path.join(dataDirectory,'Database'),'--mcp']}:
    {command:developmentArgument('engine-python')||'python',args:['-m','pari_core.studio_bridge','--data-dir',path.join(dataDirectory,'Database'),'--mcp']};
  if(['workflow.upgrade','workflow.create','workflow.snapshot','workflow.action','workflow.layout','workflow.folder.decide','workflow.folder.map'].includes(operation))return engine.request(operation,payload);
  if(operation==='engine.snapshot')return engine.request(operation,payload);
  if(operation==='engine.input.select' && keysMatch(payload,['source_instance_id','company_code']))return importEvidence({engine,directory:dataDirectory,dialog,window:mainWindow,scope:payload});
  if(operation==='engine.report.export' && keysMatch(payload,['source_instance_id','company_code','id']))return exportReport({engine,directory:dataDirectory,dialog,window:mainWindow,payload});
  if(operation==='fiscal.document.export') {
    if(!keysMatch(payload,['source_instance_id','company_code','document_id']))throw new Error('Selecione um documento fiscal.');
    const metadata=await engine.request('fiscal.document.file',payload);
    if(!/^[a-f0-9]{64}$/.test(metadata.sha256)||!Number.isSafeInteger(metadata.size)||metadata.size>2*1024*1024)throw new Error('Documento fiscal inválido.');
    const source=path.join(dataDirectory,'FiscalDocuments',metadata.sha256+'.xml');
    const stat=await fs.lstat(source);if(!stat.isFile()||stat.isSymbolicLink()||stat.size!==metadata.size)throw new Error('O arquivo fiscal mudou. Preserve o armazenamento local para revisão.');
    const content=await fs.readFile(source);
    if(require('node:crypto').createHash('sha256').update(content).digest('hex')!==metadata.sha256)throw new Error('A integridade do arquivo fiscal não foi confirmada.');
    const selected=await dialog.showSaveDialog(mainWindow,{title:'Exportar cópia do XML fiscal',defaultPath:'documento-'+metadata.sha256.slice(0,12)+'.xml',filters:[{name:'XML fiscal',extensions:['xml']}]});
    if(selected.canceled||!selected.filePath)return {canceled:true};
    await engine.request('fiscal.document.file',payload);
    await fs.writeFile(selected.filePath,content,{flag:'wx'}).catch(()=>{throw new Error('Escolha um nome novo para exportar. O Pari preserva os arquivos existentes.');});
    return {exported:true,sha256:metadata.sha256};
  }
  if(operation==='fiscal.queue') {
    const status=await fiscal.status();
    if(!status.bindings.some(b=>b.source_instance_id===payload.source_instance_id&&b.company_code===payload.company_code&&b.available))throw new Error('Vincule um certificado válido antes de consultar.');
    return engine.request(operation,payload);
  }
  if(operation==='fiscal.status' && keysMatch(payload,[]))return fiscal.status();
  if(operation==='fiscal.certificate.revoke' && keysMatch(payload,['id']))return fiscal.revoke(payload.id);
  if(operation==='fiscal.start' && keysMatch(payload,['id']))return engine.startFiscalJob(payload.id);
  if(operation==='fiscal.reprocess.start' && keysMatch(payload,['id']))return engine.startFiscalJob(payload.id,true);
  if(operation==='fiscal.certificate.select') {
    try {
      if(!keysMatch(payload,['source_instance_id','company_code','uf','password','use_workbook','workbook_password','sheet','identity_column','password_column']))throw new Error('FISCAL_REQUEST_INVALID');
      const scope={source_instance_id:payload.source_instance_id,company_code:payload.company_code};
      const company=await engine.request('fiscal.company',scope);
      const selected=await dialog.showOpenDialog(mainWindow,{title:'Selecionar certificado A1 da empresa',properties:['openFile'],filters:[{name:'Certificado A1',extensions:['pfx','p12']}]});
      if(selected.canceled||selected.filePaths.length!==1)return {canceled:true};
      let workbook=null;
      if(payload.use_workbook) {
        const selection=await dialog.showOpenDialog(mainWindow,{title:'Selecionar planilha de senhas autorizada',properties:['openFile'],filters:[{name:'Planilha Excel',extensions:['xlsx']}]});
        if(selection.canceled||selection.filePaths.length!==1)return {canceled:true};
        workbook=selection.filePaths[0];
      }
      const current=await engine.request('fiscal.company',scope);
      if(current.tax_id!==company.tax_id)throw new Error('CERTIFICATE_COMPANY_MISMATCH');
      return await fiscal.bind(current,payload,selected.filePaths[0],workbook);
    }catch(error){
      const messages={CERTIFICATE_OPEN_FAILED:'Não foi possível abrir o certificado. Confira a senha e o formato A1.',
        CERTIFICATE_COMPANY_MISMATCH:'O CNPJ do certificado não corresponde à empresa selecionada.',
        CERTIFICATE_OUTSIDE_VALIDITY:'O certificado está vencido ou ainda não está válido.',
        PASSWORD_WORKBOOK_UNIQUE_MATCH_REQUIRED:'A planilha precisa conter exatamente uma linha para o CNPJ selecionado.',
        PASSWORD_WORKBOOK_COLUMNS_REQUIRED:'Confira os nomes das colunas de CNPJ e senha na primeira linha da planilha.',
        PASSWORD_WORKBOOK_OPEN_FAILED:'Não foi possível abrir a planilha. Confira a senha de abertura e o formato Excel.',
        WORKBOOK_PASSWORD_REQUIRED:'Informe a senha de abertura da planilha protegida.',
        FISCAL_RUNTIME_REQUIRED:'O worker fiscal não está instalado. Abra um pacote com o módulo fiscal.'};
      throw new Error(messages[error?.message]||'Não foi possível vincular o certificado. Confira a atividade da empresa, o certificado e a planilha selecionada.');
    }
  }
  if(operation.startsWith('microsoft365.')) {
    try {
      if(operation==='microsoft365.list' && keysMatch(payload,[]))return await microsoft365.list();
      if(operation==='microsoft365.create')return await microsoft365.create(payload);
      if(['microsoft365.connect','microsoft365.disconnect','microsoft365.roots'].includes(operation) && keysMatch(payload,['id'])){
        if(operation==='microsoft365.connect')return await microsoft365.auth.start(await microsoft365.configuration(payload.id));
        if(operation==='microsoft365.disconnect')return await microsoft365.disconnect(payload.id);
        return await microsoft365.roots(payload.id);
      }
      if(operation==='microsoft365.folders' && keysMatch(payload,['id','drive_id','folder_id','cursor']))return await microsoft365.chooseFolders(payload.id,payload.drive_id,payload.folder_id,payload.cursor);
      if(operation==='microsoft365.bind' && keysMatch(payload,['id','drive_id','folder_id'])){
        const registration=await microsoft365.bind(payload.id,payload.drive_id,payload.folder_id);
        return await engine.request('repository.cloud.register',registration);
      }
      throw new Error('CLOUD_INVALID_REQUEST');
    } catch(error) {
      const messages={MICROSOFT_SIGN_IN_REQUIRED:'Entre na conta Microsoft para autorizar o Pari.',MICROSOFT_CONFIG_INVALID:'Confira o ID do aplicativo, a organização e a finalidade da conexão.',
        CLOUD_PERMISSION_REQUIRED:'A Microsoft não autorizou este recurso. Confira o consentimento e a concessão de acesso à biblioteca.',
        CLOUD_SITE_INVALID:'Informe o endereço HTTPS do site do SharePoint, como https://suaorganizacao.sharepoint.com/sites/Contabilidade.',
        MICROSOFT_ACCOUNT_CHANGED:'A conta mudou. Cadastre uma nova conexão e selecione a pasta novamente.',CLOUD_RETRY_LATER:'A Microsoft pediu para tentar novamente mais tarde. A configuração local foi preservada.'};
      throw new Error(messages[error?.message] || 'Não foi possível concluir a conexão Microsoft 365. Confira o login, o aplicativo registrado e a pasta autorizada.');
    }
  }
  if (operation === 'repository.select-folder') {
    if ((!keysMatch(payload,['label']) && !keysMatch(payload,['label','provider','access_mode'])) || typeof payload.label !== 'string' || !payload.label.trim() || payload.label.length > 80) throw new Error('Informe o nome da pasta.');
    if (payload.provider !== undefined && (!['filesystem','smb','google-drive-desktop','onedrive-desktop','sharepoint-desktop'].includes(payload.provider) || !['input','output','both'].includes(payload.access_mode))) throw new Error('Escolha o tipo e a finalidade da pasta.');
    const selected = await dialog.showOpenDialog(mainWindow, { title: 'Selecionar pasta de documentos', properties: ['openDirectory'] });
    if (selected.canceled || selected.filePaths.length !== 1) return { canceled: true };
    return engine.request('repository.create', { label: payload.label, root_path: selected.filePaths[0], provider:payload.provider, access_mode:payload.access_mode });
  }
  if (operation === 'repository.output.select-package') {
    if (!keysMatch(payload,['source_instance_id','company_code'])) throw new Error('Selecione a empresa do pacote.');
    const selected = await dialog.showOpenDialog(mainWindow, { title:'Selecionar manifesto do pacote aprovado',properties:['openFile'],filters:[{name:'Manifesto JSON',extensions:['json']}] });
    if (selected.canceled || selected.filePaths.length !== 1) return {canceled:true};
    if (path.basename(selected.filePaths[0]) !== 'manifest.json') throw new Error('Selecione o manifest.json do pacote.');
    return engine.request('repository.output.import',{...payload,root_path:path.dirname(selected.filePaths[0])});
  }
  if (operation === 'repository.output.start') {
    if (!keysMatch(payload,['id'])) throw new Error('Selecione uma tarefa de saída.');
    const {jobs} = await engine.request('repository.output.jobs');
    if (!jobs.some(job => job.id === payload.id && job.state === 'queued')) throw new Error('A entrega já foi iniciada ou precisa de revisão.');
    return engine.startRepositoryJob(payload.id,true);
  }
  if (operation === 'repository.index.start') {
    if(!keysMatch(payload,['id']))throw new Error('Selecione uma tarefa de indexação.');
    const {jobs}=await engine.request('repository.index.jobs');
    if(!jobs.some(j=>j.id===payload.id && j.state==='queued'))throw new Error('A indexação já foi iniciada ou precisa de revisão.');
    return engine.startRepositoryJob(payload.id,false,true);
  }
  if (operation === 'repository.queue.start') {
    if (!keysMatch(payload,['id'])) throw new Error('Selecione uma tarefa da fila.');
    const { jobs } = await engine.request('repository.queue.list',{id:payload.id});
    if (!jobs.some(job => job.id === payload.id && job.state === 'queued')) throw new Error('A tarefa já foi iniciada ou precisa ser revisada.');
    return engine.startRepositoryJob(payload.id);
  }
  if (['source.provider.status', 'source.provider.configure-file', 'source.provider.credentials-file', 'source.provider.refresh'].includes(operation)) {
    if (!keysMatch(payload, ['id']) || typeof payload.id !== 'string') throw new Error('Selecione uma conexao valida.');
    const state = await engine.request('bootstrap');
    if (!state.instances.some(i => i.id === payload.id && i.connector_id === 'alterdata.postgres' && i.enabled)) throw new Error('Habilite uma conexao Alterdata.');
    if (operation === 'source.provider.status') return eligibilityHost.status(payload.id);
    if (operation === 'source.provider.refresh') return eligibilityHost.refresh(payload.id);
    if (operation === 'source.provider.configure-file') {
      const selected = await readSelectedJson();
      return selected ? eligibilityHost.configure(payload.id, selected) : { canceled: true };
    }
    const result = await dialog.showOpenDialog(mainWindow, { title: 'Selecionar configuracao de credenciais da API', properties: ['openFile'], filters: [{ name: 'Configuracao de ambiente', extensions: ['env'] }, { name: 'Todos os arquivos', extensions: ['*'] }] });
    if (result.canceled || result.filePaths.length !== 1) return { canceled: true };
    const stat = await fs.lstat(result.filePaths[0]);
    if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 65536) throw new Error('Selecione um arquivo de configuracao de ate 64 KiB.');
    return eligibilityHost.importCredentials(payload.id, await fs.readFile(result.filePaths[0], 'utf8'));
  }
  if (operation === 'app.snapshot') {
    if (!keysMatch(payload, [])) throw new Error('Solicitação inválida.');
    return { ...(await engine.request('bootstrap')), native: { version: app.getVersion(), vault_available: await vault.available(),
      platform: process.platform, storage: 'Dados salvos neste computador', packaged: app.isPackaged }, credentials: await vault.list() };
  }
  if (['nibo.mcp.connect', 'nibo.mcp.status', 'nibo.mcp.clients', 'nibo.mcp.disconnect'].includes(operation)) {
    if (!keysMatch(payload, ['id']) || typeof payload.id !== 'string') throw new Error('Selecione uma conexao Nibo valida.');
    const state = await engine.request('bootstrap');
    const instance = state.instances.find(item => item.id === payload.id && item.connector_id === 'nibo.contador.mcp' && item.enabled);
    if (!instance) throw new Error('Habilite uma conexao Nibo Contador.');
    if (operation === 'nibo.mcp.connect') return niboMcp.start(instance.id);
    if (operation === 'nibo.mcp.clients') return niboMcp.clients(instance.id);
    if (operation === 'nibo.mcp.disconnect') return niboMcp.disconnect(instance.id);
    return niboMcp.status(instance.id);
  }
  if (operation === 'source.profile.import-file') {
    if (!keysMatch(payload, ['id'])) throw new Error('Selecione uma conexao valida.');
    const selected = await readSelectedJson();
    if (!selected) return { canceled: true };
    return engine.request('source.profile.import', { id: payload.id, profile: selected });
  }
  if (operation === 'alterdata.discover' || operation === 'source.directory' || operation === 'source.summary') {
    if (!keysMatch(payload, operation === 'source.summary' ? ['id', 'credential_id', 'company_code'] : ['id', 'credential_id']) || typeof payload.id !== 'string' || typeof payload.credential_id !== 'string') {
      throw new Error('Solicitação de descoberta inválida.');
    }
    const state = await engine.request('bootstrap');
    const instance = state.instances.find(item => item.id === payload.id && item.connector_id === 'alterdata.postgres' && item.enabled);
    if (!instance) throw new Error('Habilite uma instância Alterdata configurada antes da descoberta.');
    const credential = (await vault.list()).find(item => item.id === payload.credential_id && item.instance_id === instance.id && !item.revoked);
    if (!credential) throw new Error('Selecione uma credencial ativa vinculada a esta instância.');
    const provider = await eligibilityHost.read(instance.id);
    if ((credential.purpose && credential.purpose !== 'generic') || provider?.credential_id === credential.id) throw new Error('Selecione a senha PostgreSQL desta conexão. Essa credencial tem outra finalidade.');
    return vault.withCredential(credential.id, instance.id, password => engine.request(operation, { id: instance.id, password, ...(operation === 'source.summary' ? { company_code: payload.company_code } : {}) }));
  }
  if (backendOperations.has(operation)) {
    if (operation === 'connector.remove' && keysMatch(payload, ['id'])) {
      const state = await engine.request('bootstrap');
      if (!state.instances.some(item => item.id === payload.id)) throw new Error('A instância não está disponível.');
      // Revogar antes de remover impede credencial órfã ativa em caso de interrupção.
      if (state.instances.find(item => item.id === payload.id)?.connector_id === 'nibo.contador.mcp') await niboMcp.disconnect(payload.id);
      await vault.revokeInstance(payload.id);
    }
    return engine.request(operation, payload);
  }
  if (operation === 'vault.store') {
    if (!keysMatch(payload, ['label', 'value', 'instance_id'])) throw new Error('Dados da credencial inválidos.');
    const state = await engine.request('bootstrap');
    if (!state.instances.some(item => item.id === payload.instance_id && item.enabled)) throw new Error('Selecione uma instância habilitada para limitar o acesso à credencial.');
    return vault.store(payload);
  }
  if (operation === 'vault.revoke') {
    if (!keysMatch(payload, ['id']) || typeof payload.id !== 'string') throw new Error('Referência inválida.');
    const entry = (await vault.list()).find(item => item.id === payload.id && !item.revoked);
    if (entry?.label === 'Nibo Contador OAuth') { await niboMcp.disconnect(entry.instance_id); return { revoked: true }; }
    return vault.revoke(payload.id);
  }
  if (operation === 'manifest.inspect-file' || operation === 'profile.import-file') {
    if (!keysMatch(payload, [])) throw new Error('Solicitação inválida.');
    const selected = await readSelectedJson();
    if (!selected) return { canceled: true };
    return engine.request(operation === 'manifest.inspect-file' ? 'manifest.inspect' : 'profile.import',
      operation === 'manifest.inspect-file' ? { manifest: selected } : { profile: selected });
  }
  if (operation === 'profile.export-file') {
    if (!keysMatch(payload, [])) throw new Error('Solicitação inválida.');
    const profile = await engine.request('profile.export');
    const result = await dialog.showSaveDialog(mainWindow, { title: 'Exportar perfil sem credenciais', defaultPath: 'pari-perfil.json', filters: [{ name: 'JSON', extensions: ['json'] }], properties: ['showOverwriteConfirmation'] });
    if (result.canceled || !result.filePath) return { canceled: true };
    // Não sobrescrever silenciosamente: confirmação nativa + criação exclusiva inicial.
    let flags = 'wx';
    try { await fs.access(result.filePath); flags = 'w'; } catch {}
    await fs.writeFile(result.filePath, JSON.stringify(profile, null, 2), { encoding: 'utf8', flag: flags, mode: 0o600 });
    return { exported: true };
  }
  throw new Error('Esta operação não está disponível.');
}

app.whenReady().then(async () => {
  await fs.mkdir(dataDirectory, { recursive: true });
  Menu.setApplicationMenu(null);
  vault = new NativeVault(path.join(dataDirectory, 'Vault'), safeStorage);
  // A maintenance failure must preserve the active vault and keep it usable.
  await vault.archiveRevoked().catch(() => {});
  niboMcp = new NiboMcp({ vault, openExternal: url => shell.openExternal(url) });
  const niboTransport = new NiboHostTransport({ vault });
  microsoft365 = new Microsoft365Repositories({directory:dataDirectory,vault,openExternal:url=>shell.openExternal(url)});
  const fiscalSource=path.resolve(__dirname,'../../..');
  fiscal=new FiscalHost({directory:dataDirectory,vault,
    php:app.isPackaged?path.join(process.resourcesPath,'fiscal','php','php.exe'):process.env.PARI_FISCAL_PHP||path.join(fiscalSource,'private-runtime','php','php.exe'),
    worker:app.isPackaged?path.join(process.resourcesPath,'fiscal','worker','worker.php'):path.join(fiscalSource,'workers','fiscal','worker.php'),
    secretExecutable:app.isPackaged?path.join(process.resourcesPath,'engine','pari-engine.exe'):developmentArgument('engine-python')||'python',
    secretArgs:app.isPackaged?[]:['-m','pari_core.studio_bridge'],secretCwd:app.isPackaged?process.resourcesPath:fiscalSource});
  engine = new EngineBridge({
    app, dataDirectory: path.join(dataDirectory, 'Database'), pythonPath: developmentArgument('engine-python'),
    hostRequestHandler: async (operation, payload,worker) => {
      if(operation==='workflow.host') {
        if(!payload||typeof payload.operation!=='string'||typeof payload.run_id!=='string'||typeof payload.node_id!=='string')throw Error('HOST_REQUEST_REJECTED');
        const scope=await engine.request('workflow.authorize-host',{id:payload.run_id,node_id:payload.node_id,operation:payload.operation});
        if(payload.operation==='eligibility') {
          const current=await engine.request('source.companies',{id:scope.source_instance_id});
          if(current.companies.some(c=>c.external_id===scope.company_code&&c.eligible&&Date.parse(c.valid_until)>Date.now()+120000))return {valid:true};
          await eligibilityHost.refresh(scope.source_instance_id);return {valid:true};
        }
        if(payload.operation==='fiscal-status') {
          const status=await fiscal.status();return {available:status.bindings.some(b=>b.source_instance_id===scope.source_instance_id&&b.company_code===scope.company_code&&b.available)};
        }
        if(payload.operation==='accounting') {
          const credentials=(await vault.list()).filter(c=>c.instance_id===scope.source_instance_id&&!c.revoked&&(!c.purpose||c.purpose==='generic'));
          if(credentials.length!==1)return {state:'blocked',code:'WORKFLOW_CREDENTIAL_REQUIRED',checkpoint:payload.checkpoint||{}};
          if(worker?.isActive()===false)throw Error('WORKFLOW_CANCELLED');
          return vault.withCredential(credentials[0].id,scope.source_instance_id,password=>({credential:password}));
        }
        if(payload.operation==='financial') {
          const state=await engine.request('bootstrap');
          if(!state.instances.some(i=>i.id===scope.source_id&&i.enabled&&i.connector_id==='nibo.contador.mcp'))return {state:'blocked',code:'WORKFLOW_FINANCIAL_READ_REQUIRED',checkpoint:{}};
          return niboWorkflow.step(payload,scope,()=>{if(worker?.isActive()===false)throw Error('WORKFLOW_CANCELLED');return engine.request('workflow.authorize-host',{id:payload.run_id,node_id:payload.node_id,operation:'financial'});});
        }
        throw Error('HOST_REQUEST_REJECTED');
      }
      if(operation==='fiscal.collect')return fiscal.collect(payload);
      if(operation==='microsoft365.repository')return microsoft365.repository(payload);
      if (operation !== 'nibo.schedules.get'
          || !keysMatch(payload, ['instanceId', 'credentialId', 'query', 'timeoutSeconds', 'maxResponseBytes'])) {
        throw new Error('HOST_REQUEST_REJECTED');
      }
      return niboTransport.getSchedules(payload);
    },
  });
  eligibilityHost = new EligibilityHost({ directory: path.join(dataDirectory, 'PrivateProviders'), vault, engine });
  aiProvider = new AiProvider({directory:dataDirectory,vault,engine});
  const entry = path.join(__dirname, '../dist/index.html');
  niboWorkflow=new NiboWorkflow({nibo:niboMcp,vault,engine,directory:dataDirectory});
  const allowedUrl = pathToFileURL(entry).href;
  const isolatedSession = session.fromPartition('persist:pari-studio');
  isolatedSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  isolatedSession.setPermissionCheckHandler(() => false);
  isolatedSession.webRequest.onBeforeRequest((details, callback) => {
    callback({ cancel: !['file:', 'data:', 'devtools:'].includes(new URL(details.url).protocol) });
  });
  mainWindow = new BrowserWindow({ title: 'Pari', width: 1440, height: 960, minWidth: 375, minHeight: 600,
    backgroundColor: '#F4F6F9', show: process.env.PARI_TEST_HIDDEN !== '1', autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false,
      sandbox: true, webSecurity: true, spellcheck: false, session: isolatedSession } });
  mainWindow.on('close',()=>{quitting=true;});
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event, url) => { if (url !== allowedUrl) event.preventDefault(); });
  mainWindow.webContents.on('will-attach-webview', event => event.preventDefault());
  mainWindow.webContents.on('will-prevent-unload', event => event.preventDefault());
  ipcMain.handle('pari:request', (event, request) => {
    if (event.sender !== mainWindow.webContents || event.senderFrame !== mainWindow.webContents.mainFrame || event.senderFrame.url !== allowedUrl) return { ok: false, error: 'Origem não autorizada.' };
    if (!keysMatch(request, ['operation', 'payload']) || typeof request.operation !== 'string' || JSON.stringify(request).length > 256 * 1024) return { ok: false, error: 'Solicitação inválida ou muito grande.' };
    const execute = async () => {
      try { return { ok: true, data: await handle(request.operation, request.payload) }; }
      catch (error) {
        const safe = typeof error.message === 'string' && !/path|ENOENT|EPERM|JSON|Unexpected|Error:|SyntaxError/i.test(error.message);
        return { ok: false, error: safe ? error.message : 'Não foi possível concluir a operação. Confira o arquivo, os dados e as permissões.' };
      }
    };
    if(['ai.message','ai.interpret.cancel'].includes(request.operation))return execute();
    const task = queue.then(execute);
    queue = task.catch(() => {});
    return task;
  });
  try{for(const c of (await microsoft365.read()).connections)if(c.enabled&&c.root_item_id){try{const own=await microsoft365.configuration(c.id);await engine.request('repository.cloud.register',{id:own.id,label:own.label,provider:'microsoft365',service:own.provider,access_mode:own.access_mode});}catch{}}}catch{}
  await mainWindow.loadFile(entry);
  let scheduling=false;
  const workflowTimer=setInterval(async()=>{
    if(scheduling||quitting)return;scheduling=true;
    try{const due=await engine.request('workflow.ready',{});for(const id of due.ids)if(!engine.workers.has(id))await engine.startWorkflowJob(id);}catch{}finally{scheduling=false;}
  },1500);
  workflowTimer.unref();app.once('before-quit',()=>clearInterval(workflowTimer));
}).catch(() => {
  if(quitting)return;
  dialog.showErrorBox('Pari', 'Não foi possível iniciar o aplicativo. Confira os arquivos da instalação e as permissões da pasta local.');
  app.quit();
});

app.on('window-all-closed', () => app.quit());
app.on('before-quit', () => { quitting=true; stopAssistantActivity(); aiProvider?.close(); microsoft365?.close(); engine?.close(); });
