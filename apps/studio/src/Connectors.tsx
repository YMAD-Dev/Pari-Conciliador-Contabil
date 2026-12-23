import IntegrationLogo from './IntegrationLogo';
import './integrations-layout.css';
import SourceContext from './SourceContext';
import { NiboMcpCard, NiboMcpSetup } from './NiboMcp';
import { useEffect, useState, type FormEvent } from 'react';
import { Check, CircleDot, FlaskConical, PlugZap, Plus, Settings2, ShieldCheck, TestTubeDiagonal, Trash2, Upload, X } from 'lucide-react';
import { Form, Button, Busy, Dialog, EmptyState, Notice } from './components';
import { request, capabilityLabel, dateLabel, type ConnectorInstance, type Manifest, type PageProps } from './types';

type InspectResult = { name: string; id: string; version: string; message: string; executable: boolean; capabilities: string[]; permissions: string[]; canceled?: boolean };

export default function Connectors({ snapshot, run, busy, error, onOpenDocuments }: PageProps & {onOpenDocuments?:()=>void}) {
  const [detailsId,setDetailsId]=useState('');
  const [tab, setTab] = useState<'installed' | 'catalog'>('installed');
  const [adding, setAdding] = useState<Manifest | null>(null);
  const [editing, setEditing] = useState<ConnectorInstance | null>(null);
  const [removing, setRemoving] = useState<ConnectorInstance | null>(null);
  const [sourceInstance, setSourceInstance] = useState<{ id: string; credentialId: string } | null>(null);
  const [inspected, setInspected] = useState<InspectResult | null>(null);
  const [credentialSelection, setCredentialSelection] = useState<Record<string, string>>({});

  return <><div className="page-heading"><div><h1>Integrações</h1><p>Escolha suas fontes e acompanhe cada conexão.</p></div><Button onClick={() => setTab('catalog')}><Plus size={17} />Adicionar conexão</Button></div>
    <div className="tabs" role="tablist" aria-label="Área de integrações"><button role="tab" aria-selected={tab === 'installed'} aria-controls="connector-panel" id="installed-tab" onClick={() => setTab('installed')}>Minhas conexões<span>{snapshot.instances.length}</span></button><button role="tab" aria-selected={tab === 'catalog'} aria-controls="connector-panel" id="catalog-tab" onClick={() => setTab('catalog')}>Catálogo</button></div>
    <section id="connector-panel" role="tabpanel" aria-labelledby={tab === 'installed' ? 'installed-tab' : 'catalog-tab'}>
      {tab === 'installed' && (snapshot.instances.length ? <div className="connector-list">{snapshot.instances.map(instance => {
        if (instance.connector_id === 'nibo.finance') return <article className="panel connector-instance" key={instance.id}><h2>{instance.label} (API Financeira legada)</h2><p>Para conectar o escritorio por MCP, adicione Nibo Contador no catalogo. Esta configuracao anterior foi preservada.</p><Button variant="quiet" disabled={busy} onClick={() => setRemoving(instance)}>Remover conexao anterior</Button></article>;
        if (instance.connector_id === 'nibo.contador.mcp') return <NiboMcpCard key={instance.id} instance={instance} run={run} busy={busy} onRemove={() => setRemoving(instance)} />;
        const credentials = snapshot.credentials.filter(item => item.instance_id === instance.id && !item.revoked && item.purpose !== 'customer-eligibility-oauth');
        const nibo = instance.connector_id === 'nibo.finance';
        const alterdata = instance.connector_id === 'alterdata.postgres';
        const credentialId = credentialSelection[instance.id] || credentials[0]?.id || '';
        return <article className="panel connector-instance" key={instance.id}>
          <div className="connector-identity"><span className="connector-icon"><IntegrationLogo name={instance.connector_id}/></span><div><h2>{instance.label}</h2><p>{instance.manifest.name}<span className="version">v{instance.manifest.version}</span></p></div><span className={`status ${!instance.enabled ? 'neutral' : instance.state === 'healthy' ? 'success' : 'ready'}`}>{!instance.enabled ? <X size={13} /> : instance.state === 'healthy' ? <Check size={13} /> : <CircleDot size={13} />}{!instance.enabled ? 'Desabilitada' : instance.state === 'healthy' ? 'Teste aprovado' : 'Não testada'}</span></div>
          <Button variant="secondary" onClick={()=>setDetailsId(instance.id)}>Detalhes de {instance.label}</Button>
          {detailsId===instance.id&&<Dialog drawer title={instance.label} onClose={()=>setDetailsId('')}>
          <div className="capability-list">{instance.manifest.capabilities.map(capability => <span key={capability}>{capabilityLabel(capability)}</span>)}<span>{nibo ? 'Conector experimental' : alterdata ? 'Descoberta somente leitura' : 'Demonstração local'}</span></div>
          <p className="connector-result">{instance.last_tested ? <>{instance.last_result}<small>Último teste: {dateLabel(instance.last_tested)}</small></> : nibo ? 'Teste faz uma consulta de leitura ao Nibo; não sincroniza nem grava movimentos.' : alterdata ? 'Descubra o catálogo PostgreSQL. O vínculo por empresa fica pendente até validar o provedor de elegibilidade.' : 'Teste esta instância para conferir o contrato e as permissões demonstrativas.'}</p>
          {(nibo || alterdata) && <label className="field">Credencial no Cofre<select value={credentialId} onChange={event => setCredentialSelection(value => ({ ...value, [instance.id]: event.target.value }))}><option value="">Cadastre uma credencial para esta conexão no Cofre</option>{credentials.map(item => <option value={item.id} key={item.id}>{item.label}</option>)}</select></label>}
          <div className="form-actions"><Button variant="secondary" onClick={()=>{setDetailsId('');setEditing(instance);}}>Configurar</Button><Button onClick={()=>setDetailsId('')}>Fechar detalhes</Button></div></Dialog>}
          <div className="connector-toolbar">{alterdata && <Button variant="secondary" disabled={busy || !instance.enabled} onClick={() => setSourceInstance({ id: instance.id, credentialId })}>Empresas e fontes</Button>}<Button variant="secondary" disabled={busy || !instance.enabled || ((nibo || alterdata) && !credentialId)} onClick={() => { const operation = alterdata ? 'alterdata.discover' : 'connector.test'; const payload = (nibo || alterdata) ? { id: instance.id, credential_id: credentialId } : { id: instance.id }; const message = alterdata ? 'Inventário local salvo. Vínculo por empresa aguarda elegibilidade.' : nibo ? 'Consulta de leitura ao Nibo aprovada.' : 'Teste demonstrativo aprovado. Nenhum serviço externo foi acessado.'; void run(operation, payload, message); }}><TestTubeDiagonal size={16} />{alterdata ? 'Descobrir tabelas' : 'Testar conexão'}</Button><Button variant="quiet" disabled={busy} onClick={() => setEditing(instance)}><Settings2 size={16} />Configurar</Button><label className="switch"><input type="checkbox" aria-label={`Habilitar ${instance.label}`} checked={instance.enabled} disabled={busy} onChange={event => { void run('connector.toggle', { id: instance.id, enabled: event.target.checked }, event.target.checked ? 'Instância habilitada.' : 'Instância desabilitada.'); }} /><span aria-hidden="true" /><small>{instance.enabled ? 'Habilitada' : 'Desabilitada'}</small></label><button className="icon-button remove-connection" aria-label={`Remover ${instance.label}`} disabled={busy} onClick={() => setRemoving(instance)}><Trash2 size={17} /></button></div>
        </article>;
      })}</div> : <div className="panel"><EmptyState icon={<PlugZap size={29} />} title="Suas fontes começam aqui" actions={<Button onClick={() => setTab('catalog')}><Plus size={16} />Conhecer o catálogo</Button>}>Adicione uma conexão demonstrativa ou configure um conector experimental.</EmptyState></div>)}
      {tab === 'catalog' && <><Notice>Conecte sua conta Nibo Contador pelo MCP oficial ou configure a descoberta local do Alterdata.</Notice><div className="catalog-list">{snapshot.catalog.map(manifest => {
        const mcp = manifest.id === 'nibo.contador.mcp';
        const nibo = manifest.id === 'nibo.finance';
        const alterdata = manifest.id === 'alterdata.postgres';
        return <article className="panel catalog-item" key={manifest.id}><span className="connector-icon"><IntegrationLogo name={manifest.id}/></span><div className="catalog-description"><span className="pill blue"><FlaskConical size={13} />{mcp ? 'MCP oficial' : nibo ? 'Experimental' : alterdata ? 'Somente leitura' : 'Demonstração'}</span><h2>{manifest.name}</h2><p>{mcp ? 'Conecte sua conta do Nibo Contador pelo navegador para consultar clientes e descobrir as ferramentas do escritorio. Sem token manual ou identificador interno.' : nibo ? 'Teste uma consulta somente leitura com token armazenado no Cofre. A validação não importa nem altera agendamentos.' : alterdata ? 'Inventarie schemas, tabelas, views, colunas, chaves e índices da instalação autorizada. A associação por empresa é outra etapa.' : manifest.category === 'accounting' ? 'Conheça os contratos contábeis com exemplos sintéticos.' : 'Explore metadados de documentos virtuais, sem ler arquivos do computador.'}</p><div className="capability-list">{manifest.capabilities.map(capability => <span key={capability}>{capabilityLabel(capability)}</span>)}</div></div><div className="catalog-action"><span>v{manifest.version}</span><Button variant="secondary" disabled={busy} onClick={() => setAdding(manifest)}><Plus size={16} />Adicionar</Button></div></article>;
      })}</div><div className="private-package"><div><ShieldCheck size={21} /><span><strong>Tem um conector independente?</strong><small>Confira compatibilidade e permissões do manifesto. Nenhum código externo será instalado ou executado.</small></span></div><Button variant="secondary" disabled={busy} onClick={async () => { const result = await run<InspectResult>('manifest.inspect-file'); if (result && !result.canceled) setInspected(result); }}><Upload size={16} />Inspecionar manifesto</Button></div></>}
    </section>
    {tab==='installed'&&<RepositoryConnections onOpen={onOpenDocuments}/>}
    {sourceInstance && <SourceContext instanceId={sourceInstance.id} credentialId={sourceInstance.credentialId} run={run} busy={busy} error={error} onClose={() => setSourceInstance(null)} />}
    {adding?.id === 'nibo.contador.mcp' && <NiboMcpSetup snapshot={snapshot} run={run} busy={busy} error={error} onClose={() => { setAdding(null); setTab('installed'); }} />}
    {(adding || editing) && adding?.id !== 'nibo.contador.mcp' && <ConnectionForm manifest={adding ?? editing!.manifest} instance={editing} snapshot={snapshot} run={run} busy={busy} error={error} onClose={() => { setAdding(null); setEditing(null); if (adding) setTab('installed'); }} />}
    {removing && <Dialog title="Remover conexão?" busy={busy} error={error} onClose={() => setRemoving(null)}><p>A instância <strong>{removing.label}</strong> será removida. As credenciais vinculadas serão revogadas. O histórico de auditoria será preservado.</p><div className="form-actions"><Button variant="secondary" disabled={busy} onClick={() => setRemoving(null)}>Cancelar</Button><Button variant="danger" disabled={busy} onClick={async () => { if (await run('connector.remove', { id: removing.id }, 'Conexão removida e credenciais vinculadas revogadas.')) setRemoving(null); }}>{busy ? <Busy /> : <><Trash2 size={16} />Remover conexão</>}</Button></div></Dialog>}
    {inspected && <Dialog title="Manifesto inspecionado" onClose={() => setInspected(null)}><h3>{inspected.name}</h3><p>Versão {inspected.version}</p><div className="capability-list">{inspected.capabilities.map(capability => <span key={capability}>{capabilityLabel(capability)}</span>)}</div><Notice>{inspected.message}</Notice><h3>Permissões declaradas</h3><ul className="plain-list">{inspected.permissions.map(permission => <li key={permission}>{permission}</li>)}</ul></Dialog>}
  </>;
}

function ConnectionForm({ manifest, instance, snapshot, run, busy, error, onClose }: Pick<PageProps, 'snapshot' | 'run' | 'busy' | 'error'> & { manifest: Manifest; instance: ConnectorInstance | null; onClose: () => void }) {
  const [label, setLabel] = useState(instance?.label ?? manifest.name);
  const [size, setSize] = useState(instance?.sample_size ?? 3);
  const [companyId, setCompanyId] = useState(String(instance?.configuration.company_id ?? ''));
  const [host, setHost] = useState(String(instance?.configuration.host ?? ''));
  const [port, setPort] = useState(String(instance?.configuration.port ?? 5432));
  const [database, setDatabase] = useState(String(instance?.configuration.database ?? ''));
  const [username, setUsername] = useState(String(instance?.configuration.username ?? ''));
  const [password, setPassword] = useState('');
  const [sslmode, setSslmode] = useState(String(instance?.configuration.sslmode ?? 'require'));
  const [sslrootcert, setSslrootcert] = useState(String(instance?.configuration.sslrootcert ?? ''));
  const [advanced, setAdvanced] = useState(false);
  const [pendingInstanceId, setPendingInstanceId] = useState('');
  const nibo = manifest.id === 'nibo.finance';
  const alterdata = manifest.id === 'alterdata.postgres';

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (alterdata) {
      let instanceId = instance?.id ?? pendingInstanceId;
      if (!instanceId) {
        const previousIds = new Set(snapshot.instances.map(item => item.id));
        const created = await run<{ instances: ConnectorInstance[] }>('connector.install', {
          connector_id: manifest.id, label: label.trim() || manifest.name, sample_size: 1,
          host: host.trim(), port: Number(port), database: database.trim() || null,
          username: username.trim(), sslmode, sslrootcert: sslrootcert.trim() || null,
        });
        if (!created) return;
        instanceId = created.instances.find(item => item.connector_id === manifest.id && !previousIds.has(item.id))?.id ?? '';
        if (!instanceId) return;
        setPendingInstanceId(instanceId);
      } else {
        const updated = await run('connector.configure', {
          id: instanceId, label: label.trim() || manifest.name, sample_size: 1,
          host: host.trim(), port: Number(port), database: database.trim() || null,
          username: username.trim(), sslmode, sslrootcert: sslrootcert.trim() || null,
        });
        if (!updated) return;
      }
      let credentialId = snapshot.credentials.find(item => item.instance_id === instanceId && !item.revoked)?.id ?? '';
      if (password) {
        const stored = await run<{ id: string }>('vault.store', {
          label: 'Senha PostgreSQL', value: password, instance_id: instanceId,
        }, 'Senha protegida no Cofre deste computador.');
        if (!stored) return;
        credentialId = stored.id;
        setPassword('');
      }
      if (!credentialId) return;
      const discovered = await run('alterdata.discover', { id: instanceId, credential_id: credentialId }, 'Descoberta finalizada. Confira o resultado na conexao.');
      if (discovered) onClose();
      return;
    }

    const payload = { ...(instance ? { id: instance.id } : { connector_id: manifest.id }), label,
      sample_size: nibo ? 1 : size, ...(nibo ? { company_id: companyId.trim() } : {}) };
    const result = await run(instance ? 'connector.configure' : 'connector.install', payload,
      instance ? 'Configuração salva.' : nibo ? 'Conector Nibo adicionado. Cadastre o token no Cofre para testar.' : 'Conexão demonstrativa adicionada.');
    if (result) onClose();
  };

  return <Dialog title={alterdata ? (instance ? 'Alterdata' : 'Conectar ao Alterdata') : instance ? 'Configurar conexão' : 'Adicionar conexão'} busy={busy} error={error} onClose={onClose}>
    {!alterdata && <p>{manifest.name} <span className="version">v{manifest.version}</span></p>}
    <Form onSubmit={event => { void save(event); }}>
      {alterdata ? <>
        <label className="field">Servidor ou IP<input autoFocus value={host} onChange={event => setHost(event.target.value)} placeholder="Ex.: 192.168.1.10" autoComplete="off" required /></label>
        <label className="field">Usuário<input value={username} onChange={event => setUsername(event.target.value)} placeholder="Usuário do banco Alterdata" autoComplete="username" required /></label>
        {<label className="field">Senha<input type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="new-password" required={!instance && !pendingInstanceId} /><small>A senha é salva diretamente no Cofre deste computador.</small></label>}
        <Notice>O Pari usa a porta padrão 5432 e localiza os bancos acessíveis. A descoberta lê estruturas, sem ler lançamentos.</Notice>
        <button className="text-button" type="button" aria-expanded={advanced} onClick={() => setAdvanced(value => !value)}>{'Detalhes tecnicos'}</button>
        {advanced && <div className="connector-advanced"><label className="field">Nome do banco (deixe vazio para localizar automaticamente)<input value={database} onChange={event => setDatabase(event.target.value)} placeholder="Localizar automaticamente" autoComplete="off" /></label><div style={{ display: 'grid', gridTemplateColumns: 'minmax(90px, 1fr) minmax(0, 2fr)', gap: 12 }}><label className="field">Porta<input type="number" min="1" max="65535" value={port} onChange={event => setPort(event.target.value)} required /></label><label className="field">Seguranca da conexao<select value={sslmode} onChange={event => setSslmode(event.target.value)}><option value="prefer">TLS quando disponivel</option><option value="require">Exigir criptografia</option><option value="verify-ca">Validar certificado da empresa</option><option value="verify-full">Validar certificado e nome do servidor</option></select></label></div>{(sslmode === 'verify-ca' || sslmode === 'verify-full') && <label className="field">Caminho do certificado CA<input value={sslrootcert} onChange={event => setSslrootcert(event.target.value)} autoComplete="off" placeholder="Opcional" /></label>}<label className="field">Nome da conexao<input value={label} onChange={event => setLabel(event.target.value)} maxLength={80} /></label><small>TLS automatico criptografa a conexao quando o servidor oferece suporte. Se nao oferecer, os dados podem trafegar sem criptografia; use somente em rede confiavel.</small></div>}
        {instance && <p className="muted">Deixe a senha vazia para usar a credencial ja salva.</p>}
      </> : <>
        <label className="field">Nome da conexão<input autoFocus value={label} onChange={event => setLabel(event.target.value)} maxLength={80} required /></label>
        {nibo ? <label className="field">Identificador da empresa no Pari<input value={companyId} onChange={event => setCompanyId(event.target.value)} maxLength={128} required /><small>Use um identificador já confirmado no cadastro do Pari. O teste consulta somente o Nibo vinculado ao token.</small></label> : <label className="field">Tamanho da amostra<select value={size} onChange={event => setSize(Number(event.target.value))}><option value={1}>1 registro sintético</option><option value={2}>2 registros sintéticos</option><option value={3}>3 registros sintéticos</option></select></label>}
        <h3>Capacidades desta conexão</h3><div className="capability-list">{manifest.capabilities.map(capability => <span key={capability}>{capabilityLabel(capability)}</span>)}</div><Notice><strong>{nibo ? 'Acesso externo somente após teste explícito' : 'Acesso limitado à demonstração'}</strong>{nibo ? 'O token fica no Cofre do sistema operacional. O teste usa GET no endpoint fixo de agendamentos e não grava dados no Pari.' : 'Permissão: leitura de dados sintéticos. Nenhuma pasta, rede ou credencial é acessada.'}</Notice>
      </>}
      <div className="form-actions"><Button variant="secondary" disabled={busy} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy || (nibo && !companyId.trim()) || (alterdata && (!host.trim() || !username.trim() || (!instance && !pendingInstanceId && !password)))}>{busy ? <Busy /> : alterdata ? 'Conectar e localizar bancos' : instance ? 'Salvar configuração' : 'Adicionar conexão'}</Button></div>
    </Form>
  </Dialog>;
}

function RepositoryConnections({onOpen}:{onOpen?:()=>void}){
 const [repos,setRepos]=useState<{id:string;label:string;provider?:string;enabled:boolean;access_mode?:string}[]>([]);const [selected,setSelected]=useState('');
 useEffect(()=>{let active=true;void request<{repositories:typeof repos}>('repository.list').then(v=>{if(active)setRepos(v.repositories);}).catch(()=>{});return()=>{active=false;};},[]);
 const item=repos.find(r=>r.id===selected);
 return <><div className="connector-list repository-connections">{repos.map(r=><article className="panel connector-instance" key={r.id}><IntegrationLogo name={r.label+' '+r.provider} kind="repository"/><h2>{r.label}</h2><p>{r.enabled?'Fonte configurada':'Fonte desabilitada'}</p><Button variant="secondary" onClick={()=>setSelected(r.id)}>Detalhes de {r.label}</Button></article>)}</div>{item&&<Dialog drawer title={item.label} onClose={()=>setSelected('')}><IntegrationLogo name={item.label+' '+item.provider} kind="repository" size={52}/><h3>Fonte de documentos</h3><p>{item.enabled?'Configura??o habilitada. A disponibilidade dos documentos ? conferida durante a consulta.':'Configura??o desabilitada.'}</p><p>Modo: {item.access_mode==='output'?'Sa?da':item.access_mode==='both'?'Entrada e sa?da':'Entrada'}</p>{onOpen&&<Button onClick={()=>{setSelected('');onOpen();}}>Abrir documentos</Button>}</Dialog>}</>;
}
