import { useEffect, useState } from 'react';
import { FileText, FolderOpen, FolderPlus, RefreshCw } from 'lucide-react';
import { Button, Dialog, EmptyState, Notice } from './components';
import { request, type PageProps } from './types';
import OutputDeliveries from './OutputDeliveries';
import CloudRepositories from './CloudRepositories';
import RepositoryIndex from './RepositoryIndex';

type Repository = { id: string; label: string; kind: string; root_path: string; enabled: boolean; provider?: string; access_mode?: string };
const PROVIDERS: Record<string,string> = {filesystem:'Pasta local',smb:'Pasta de rede', 'google-drive-desktop':'Google Drive para computador','onedrive-desktop':'OneDrive neste computador','sharepoint-desktop':'SharePoint sincronizado'};
type Resource = { resource_id: string; name: string; size: number; version: string };
type Listing = { folder_id: string; parent_id: string | null; folders: { id: string; name: string }[]; resources: Resource[]; next_cursor: string | null };
type Company = { external_id: string; name: string; eligible: boolean; valid_until: string | null };
type Job = { id: string; repository_label: string; resource_id: string; company_code: string; state: string; error_code: string | null; attempts: number; lease_until?: string | null };
type Document = { id: string; company_code: string; size: number; sha256: string; source_count: number; identity_state: string };
const JOB_LABELS: Record<string, string> = { queued: 'Na fila', running: 'Preparando', succeeded: 'Preparado', blocked: 'Revisar acesso ou origem', failed: 'Falhou', interrupted: 'Interrompido' };
const ERROR_LABELS: Record<string, string> = {
  CURRENT_COMPANY_ELIGIBILITY_REQUIRED: 'Atualize a atividade da empresa antes de retomar.',
  REPOSITORY_SOURCE_CHANGED: 'O arquivo mudou. Atualize a pasta e selecione a versão atual.',
  REPOSITORY_ROOT_CHANGED: 'O local da pasta mudou; selecione-a novamente.',
  REPOSITORY_CREDENTIAL_CONTENT_BLOCKED: 'O arquivo parece conter credenciais e não foi preparado como documento.',
};
const bytes = (value: number) => value < 1024 ? `${value} B` : value < 1024 * 1024 ? `${(value / 1024).toFixed(1)} KiB` : `${(value / (1024 * 1024)).toFixed(1)} MiB`;

export default function Repositories({ snapshot, run, busy }: PageProps) {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selected, setSelected] = useState('');
  const [listing, setListing] = useState<Listing | null>(null);
  const [history, setHistory] = useState<(string | null)[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [label, setLabel] = useState('Documentos da contabilidade');
  const [provider,setProvider]=useState('filesystem');
  const [accessMode,setAccessMode]=useState('input');
  const [error, setError] = useState('');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const sources = snapshot.instances.filter(i => i.connector_id === 'alterdata.postgres' && i.enabled);
  const [sourceId, setSourceId] = useState(() => sources[0]?.id || '');
  const [company, setCompany] = useState('');
  const [companies, setCompanies] = useState<Company[]>([]);
  const [clock, setClock] = useState(Date.now);
  const activeCompanies = companies.filter(c => c.eligible && c.valid_until && Date.parse(c.valid_until) > clock);
  const hasCurrentCompany = activeCompanies.some(c => c.external_id === company);
  const refresh = async () => {
    try {
      const [repos, tasks, docs] = await Promise.all([
        request<{ repositories: Repository[] }>('repository.list'), request<{ jobs: Job[] }>('repository.queue.list'), request<{ documents: Document[] }>('repository.documents'),
      ]);
      setRepositories(repos.repositories); setJobs(tasks.jobs); setDocuments(docs.documents);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Não foi possível atualizar os documentos.'); }
  };
  const refreshCompanies = async () => {
    if (!await run('source.provider.refresh', { id: sourceId })) return;
    try {
      const response = await request<{ companies: Company[] }>('source.companies', { id: sourceId });
      setCompanies(response.companies); setClock(Date.now()); setError('');
    } catch { setCompanies([]); setCompany(''); setError('Não foi possível confirmar a atividade das empresas. Atualize para tentar novamente.'); }
  };
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [repos, tasks, docs] = await Promise.all([
          request<{ repositories: Repository[] }>('repository.list'), request<{ jobs: Job[] }>('repository.queue.list'), request<{ documents: Document[] }>('repository.documents'),
        ]);
        if (active) { setRepositories(repos.repositories); setJobs(tasks.jobs); setDocuments(docs.documents); }
      } catch (reason) { if (active) setError(reason instanceof Error ? reason.message : 'Não foi possível consultar os documentos.'); }
    };
    void load();
    const timer = window.setInterval(() => { setClock(Date.now()); void load(); }, 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  useEffect(() => {
    let active = true;
    setCompany(''); setCompanies([]);
    if (sourceId) void request<{ companies: Company[] }>('source.companies', { id: sourceId })
      .then(result => { if (active) setCompanies(result.companies); })
      .catch(() => { if (active) setError('Confirme a atividade das empresas em Integrações.'); });
    return () => { active = false; };
  }, [sourceId]);
  const browse = async (id: string, folder = '', next: string | null = null) => {
    const result = await run<Listing>('repository.browse', { id, folder_id: folder, cursor: next });
    if (result) {
      setListing(result); setSelected(id); setCursor(next); setError('');
      try{const mappings=await request<{mappings:{folder_id:string;source_instance_id:string;company_code:string}[]}>('repository.mapping.list',{id});
        const mapping=mappings.mappings.find(m=>m.folder_id===result.folder_id && m.source_instance_id===sourceId);
        if(mapping && activeCompanies.some(c=>c.external_id===mapping.company_code))setCompany(mapping.company_code);
      }catch{setError('A pasta abriu, mas não foi possível consultar seus vínculos com empresas.');}
    }
  };
  return <>
    <div className="page-heading"><div><h1>Documentos</h1><p>Organize pastas e prepare arquivos para conferência, preservando a origem.</p></div><Button onClick={() => setAddOpen(true)} disabled={busy}><FolderPlus size={17} />Adicionar pasta</Button></div>
    {error && <p role="alert" className="field-error">{error}</p>}
    {!repositories.length ? <EmptyState icon={<FolderOpen size={28} />} title="Escolha onde seus documentos ficam">Adicione uma pasta deste computador ou uma pasta de rede à qual seu usuário já tenha acesso.</EmptyState> : <section className="panel documents-panel">
      <label htmlFor="document-repository">Pasta de documentos</label><select id="document-repository" disabled={busy} value={selected} onChange={event => { setHistory([]); if(event.target.value) void browse(event.target.value); else {setSelected('');setListing(null);} }}><option value="">Selecione uma pasta de entrada</option>{repositories.filter(repo => repo.enabled && ['input','both'].includes(repo.access_mode || 'input')).map(repo => <option key={repo.id} value={repo.id}>{repo.label} · {PROVIDERS[repo.provider || repo.kind] || 'Pasta'}</option>)}</select>
      {selected && <><p className="muted">{repositories.find(repo => repo.id === selected)?.root_path}</p><div className="connector-toolbar"><Button variant="secondary" disabled={busy} onClick={() => { setHistory([]); void browse(selected, listing?.folder_id || ''); }}><RefreshCw size={16} />Atualizar pasta</Button>{listing?.parent_id !== null && listing?.parent_id !== undefined && <Button variant="quiet" disabled={busy} onClick={() => { setHistory([]); void browse(selected, listing.parent_id!); }}>Voltar uma pasta</Button>}</div></>}
      {listing && <>
        <p>Local: {listing.folder_id || 'Pasta principal'}</p>
        <Notice>Navegar mostra nomes e tamanhos. Para preparar o conteúdo, escolha uma empresa com atividade confirmada. A identidade e o significado do documento serão conferidos em uma etapa posterior.</Notice>
        <div className="form-grid"><label>Fonte contábil<select value={sourceId} onChange={event => setSourceId(event.target.value)} disabled={busy}><option value="">Selecione a fonte</option>{sources.map(source => <option key={source.id} value={source.id}>{source.label}</option>)}</select></label><label>Empresa do documento<select aria-label="Empresa do documento" value={company} onChange={event => setCompany(event.target.value)} disabled={busy || !activeCompanies.length}><option value="">Selecione uma empresa ativa</option>{activeCompanies.map(c => <option key={c.external_id} value={c.external_id}>{c.external_id} · {c.name}</option>)}</select></label></div>
        {sourceId && <Button variant="quiet" disabled={busy} onClick={() => void refreshCompanies()}>Atualizar atividade das empresas</Button>}
        <Button variant="quiet" disabled={busy || !hasCurrentCompany} onClick={()=>void run('repository.mapping.save',{id:selected,folder_id:listing.folder_id,source_instance_id:sourceId,company_code:company},'Vínculo da pasta registrado. A identidade de cada documento continua aguardando conferência.')}>Vincular esta pasta à empresa</Button>
        <div className="table-scroll"><table><thead><tr><th>Nome</th><th>Tamanho</th><th>Ação</th></tr></thead><tbody>
          {listing.folders.map(folder => <tr key={folder.id}><td><FolderOpen size={16} /> {folder.name}</td><td>Pasta</td><td><Button variant="quiet" disabled={busy} onClick={() => { setHistory([]); void browse(selected, folder.id); }}>Abrir {folder.name}</Button></td></tr>)}
          {listing.resources.map(resource => <tr key={resource.resource_id}><td><FileText size={16} /> {resource.name}</td><td>{bytes(resource.size)}</td><td><Button variant="secondary" disabled={busy || !hasCurrentCompany} onClick={async () => { if (await run('repository.document.queue', { id: selected, resource_id: resource.resource_id, source_version: resource.version, source_instance_id: sourceId, company_code: company }, 'Documento adicionado à fila de preparação.')) await refresh(); }}>Preparar {resource.name}</Button></td></tr>)}
        </tbody></table></div>
        {!listing.folders.length && !listing.resources.length && <p>Nenhum documento compatível nesta pasta.</p>}
        <div className="form-actions"><Button variant="quiet" disabled={busy || !history.length} onClick={() => { const previous = history.at(-1) ?? null; setHistory(history.slice(0, -1)); void browse(selected, listing.folder_id, previous); }}>Página anterior</Button><Button variant="quiet" disabled={busy || !listing.next_cursor} onClick={() => { setHistory([...history, cursor]); void browse(selected, listing.folder_id, listing.next_cursor); }}>Próxima página</Button></div>
      </>}
    </section>}
    {selected && <RepositoryIndex id={selected} run={run} busy={busy} browse={folder=>{setHistory([]);void browse(selected,folder);}} />}
    {!!jobs.length && <section className="panel documents-panel"><h2>Fila de preparação</h2><p>Os arquivos originais permanecem na pasta. As cópias preparadas ficam neste computador.</p><div className="table-scroll"><table><thead><tr><th>Documento</th><th>Empresa</th><th>Situação</th><th>Ação</th></tr></thead><tbody>{jobs.map(job => <tr key={job.id}><td>{job.resource_id}<br /><small>{job.repository_label}</small></td><td>{job.company_code}</td><td>{JOB_LABELS[job.state] || job.state}{job.error_code && <p>{ERROR_LABELS[job.error_code] || 'Confira o acesso à pasta e tente novamente.'}</p>}</td><td>{job.state === 'queued' && <Button disabled={busy} onClick={async () => { await run('repository.queue.start', { id: job.id }, 'Preparação iniciada. Você pode acompanhar pela fila.'); await refresh(); }}>Executar preparação</Button>}{['failed', 'blocked', 'interrupted', 'running'].includes(job.state) && job.attempts < 3 && (job.state !== 'running' || Boolean(job.lease_until && Date.parse(job.lease_until) <= clock)) && !['REPOSITORY_SOURCE_CHANGED','REPOSITORY_CREDENTIAL_CONTENT_BLOCKED','REPOSITORY_ROOT_CHANGED','REPOSITORY_LINK_BLOCKED'].includes(job.error_code || '') && <Button variant="quiet" disabled={busy} onClick={async () => { await run('repository.job.retry', { id: job.id }); await refresh(); }}>Retomar tarefa</Button>}</td></tr>)}</tbody></table></div></section>}
    {!!documents.length && <section className="panel documents-panel"><h2>Documentos preparados</h2><Notice kind="warning">Preparado significa copiado e identificado por hash. Ainda é necessário confirmar a identidade e a competência antes de usar o documento em uma conciliação.</Notice><div className="table-scroll"><table><thead><tr><th>Empresa</th><th>Tamanho</th><th>Origens registradas</th><th>Situação</th></tr></thead><tbody>{documents.map(doc => <tr key={doc.id}><td>{doc.company_code}</td><td>{bytes(doc.size)}</td><td>{doc.source_count}</td><td>{doc.identity_state === 'storage_error' ? 'Revisar armazenamento' : 'Aguardando conferência'}</td></tr>)}</tbody></table></div></section>}
    <OutputDeliveries snapshot={snapshot} run={run} busy={busy} error="" destinations={repositories} />
    <CloudRepositories snapshot={snapshot} run={run} busy={busy} error="" />
    {addOpen && <Dialog title="Adicionar pasta de documentos" onClose={() => setAddOpen(false)} busy={busy}><p>Escolha uma pasta local, de rede ou disponível pelo aplicativo de sincronização. O Pari usará o acesso que seu usuário já possui.</p><label htmlFor="repository-label">Nome da pasta no Pari</label><input id="repository-label" value={label} maxLength={80} onChange={event => setLabel(event.target.value)} />
      <label>Tipo de armazenamento<select value={provider} onChange={e=>setProvider(e.target.value)} disabled={busy}>{Object.entries(PROVIDERS).map(([value,name])=><option key={value} value={value}>{name}</option>)}</select></label>
      <label>Uso da pasta<select value={accessMode} onChange={e=>setAccessMode(e.target.value)} disabled={busy}><option value="input">Entrada: consultar documentos</option><option value="output">Saída: entregar pacotes revisados</option><option value="both">Entrada e saída</option></select></label>
      {provider.endsWith('-desktop') && <Notice>A pasta precisa estar acessível pelo aplicativo de sincronização. O recibo local não confirma a sincronização na nuvem.</Notice>}
      {accessMode!=='input' && <Notice kind="warning">Esta pasta poderá receber novas pastas de pacotes quando você iniciar uma entrega. Arquivos existentes não serão substituídos.</Notice>}
      <div className="form-actions"><Button variant="quiet" disabled={busy} onClick={() => setAddOpen(false)}>Cancelar</Button><Button disabled={busy || !label.trim()} onClick={async () => { const result = await run<{ id?: string; canceled?: boolean }>('repository.select-folder', { label,provider,access_mode:accessMode }); if (result?.id) { await refresh(); setAddOpen(false); if(accessMode!=='output') await browse(result.id); } }}>Escolher pasta no computador</Button></div></Dialog>}
  </>;
}
