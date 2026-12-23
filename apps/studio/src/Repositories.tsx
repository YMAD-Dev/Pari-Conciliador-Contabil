import { useEffect, useState } from 'react';
import { FileText, FolderOpen, RefreshCw } from 'lucide-react';
import { Button, Dialog, EmptyState, Notice } from './components';
import { request, type PageProps } from './types';
import OutputDeliveries from './OutputDeliveries';
import DocumentPreparation from './DocumentPreparation';
import RepositoryIndex from './RepositoryIndex';

type Repository = { id: string; label: string; kind: string; root_path: string; enabled: boolean; provider?: string; access_mode?: string };
const PROVIDERS: Record<string,string> = {filesystem:'Pasta local',smb:'Pasta de rede', 'google-drive-desktop':'Google Drive para computador','onedrive-desktop':'OneDrive neste computador','sharepoint-desktop':'SharePoint sincronizado'};
type Resource = { resource_id: string; name: string; size: number; version: string };
type Listing = { folder_id: string; parent_id: string | null; folders: { id: string; name: string }[]; resources: Resource[]; next_cursor: string | null };
type Company = { external_id: string; name: string; eligible: boolean; valid_until: string | null };
const bytes = (value: number) => value < 1024 ? `${value} B` : value < 1024 * 1024 ? `${(value / 1024).toFixed(1)} KiB` : `${(value / (1024 * 1024)).toFixed(1)} MiB`;

export default function Repositories({ snapshot, run, busy, onConfigure }: PageProps & {onConfigure?:()=>void}) {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selected, setSelected] = useState('');
  const [listing, setListing] = useState<Listing | null>(null);
  const [history, setHistory] = useState<(string | null)[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [deliveriesOpen,setDeliveriesOpen]=useState(false);
  const [error, setError] = useState('');
  const sources = snapshot.instances.filter(i => i.connector_id === 'alterdata.postgres' && i.enabled);
  const [sourceId, setSourceId] = useState(() => sources[0]?.id || '');
  const [company, setCompany] = useState('');
  const [companies, setCompanies] = useState<Company[]>([]);
  const [clock, setClock] = useState(Date.now);
  const activeCompanies = companies.filter(c => c.eligible && c.valid_until && Date.parse(c.valid_until) > clock);
  const hasCurrentCompany = activeCompanies.some(c => c.external_id === company);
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
        const repos = await request<{ repositories: Repository[] }>('repository.list');
        if (active) { setRepositories(repos.repositories); }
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
    <div className="page-heading"><div><h1>Documentos</h1><p>Consulte arquivos e acompanhe a preparação.</p></div><div className="button-row">{onConfigure&&<Button variant="secondary" onClick={onConfigure}>Gerenciar fontes</Button>}<Button variant="secondary" onClick={()=>setDeliveriesOpen(true)}>Entregas</Button></div></div>
    {error && <p role="alert" className="field-error">{error}</p>}
    {!repositories.some(r=>r.enabled&&['input','both'].includes(r.access_mode||'input')) ? <EmptyState icon={<FolderOpen size={28} />} title="Escolha onde seus documentos ficam">Cadastre suas pastas e contas em Integrações.</EmptyState> : <section className="panel documents-panel">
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
          {listing.resources.map(resource => <tr key={resource.resource_id}><td><FileText size={16} /> {resource.name}</td><td>{bytes(resource.size)}</td><td><Button variant="secondary" disabled={busy || !hasCurrentCompany} onClick={async () => { await run('repository.document.queue', { id: selected, resource_id: resource.resource_id, source_version: resource.version, source_instance_id: sourceId, company_code: company }, 'Documento adicionado à fila de preparação.'); }}>Preparar {resource.name}</Button></td></tr>)}
        </tbody></table></div>
        {!listing.folders.length && !listing.resources.length && <p>Nenhum documento compatível nesta pasta.</p>}
        <div className="form-actions"><Button variant="quiet" disabled={busy || !history.length} onClick={() => { const previous = history.at(-1) ?? null; setHistory(history.slice(0, -1)); void browse(selected, listing.folder_id, previous); }}>Página anterior</Button><Button variant="quiet" disabled={busy || !listing.next_cursor} onClick={() => { setHistory([...history, cursor]); void browse(selected, listing.folder_id, listing.next_cursor); }}>Próxima página</Button></div>
      </>}
    </section>}
    {selected && <RepositoryIndex id={selected} run={run} busy={busy} browse={folder=>{setHistory([]);void browse(selected,folder);}} />}
    <DocumentPreparation source={sourceId} company={company} run={run} busy={busy}/>
    {deliveriesOpen&&<Dialog drawer title="Entregas" onClose={()=>setDeliveriesOpen(false)} busy={busy}><div className="document-deliveries"><OutputDeliveries snapshot={snapshot} run={run} busy={busy} error="" destinations={repositories}/></div></Dialog>}

  </>;
}
