import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowRight, CircleAlert, CircleCheck, Database, FolderOpen, House, KeyRound, LoaderCircle, MessageSquare, PlugZap, Settings2, Workflow, X } from 'lucide-react';
import Assistant from './Assistant';
import Dashboard from './Dashboard';
import Connectors from './Connectors';
import Vault from './Vault';
import Settings from './Settings';
import Onboarding from './Onboarding';
import Repositories from './Repositories';
import Fiscal from './Fiscal';
const WorkflowView=lazy(()=>import('./Workflow'));
import { Button } from './components';
import NavigationMenu from './NavigationMenu';
import { request, type Snapshot } from './types';

type Page = 'overview' | 'reconciliations' | 'connectors' | 'documents' | 'fiscal' | 'vault' | 'settings' | 'assistant';
const navigation = [{ id: 'overview', label: 'Visão geral', icon: House }, { id: 'reconciliations', label: 'Conciliações', icon: Workflow },
  { id: 'assistant', label: 'Assistente', icon: MessageSquare }, { id: 'connectors', label: 'Integrações', icon: PlugZap }, { id: 'documents', label: 'Documentos', icon: FolderOpen }, { id: 'fiscal', label: 'Documentos fiscais', icon: Database }, { id: 'vault', label: 'Cofre de credenciais', icon: KeyRound }, { id: 'settings', label: 'Configurações', icon: Settings2 }] as const;

export default function App() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [page, setPage] = useState<Page>('overview');
  const [workflowId,setWorkflowId]=useState('');
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const mounted = useRef(true);
  const lock = useRef(false);
  const content = useRef<HTMLElement>(null);

  useEffect(() => {
    let active = true;
    mounted.current = true;
    setLoading(true);
    request<Snapshot>('app.snapshot').then(result => { if (active) { setSnapshot(result); setError(''); } })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Não foi possível abrir seu espaço.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; mounted.current = false; };
  }, [attempt]);

  async function run<T = Record<string, unknown>>(operation: string, payload: Record<string, unknown> = {}, message = ''): Promise<T | null> {
    if (lock.current) return null;
    lock.current = true;
    setBusy(true); setError(''); setToast('');
    try {
      const result = await request<T>(operation, payload);
      const refreshed = await request<Snapshot>('app.snapshot');
      if (mounted.current) { setSnapshot(refreshed); if (message) setToast(message); }
      return result;
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : 'Não foi possível concluir a operação.');
      return null;
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function navigate(next: Page) {
    setWorkflowId('');
    setPage(next); setError(''); setToast('');
    window.scrollTo({top:0,behavior:'instant'});
    content.current?.focus({ preventScroll: true });
  }

  const feedback = <>{error && <div className="feedback error" role="alert"><CircleAlert size={19} /><span>{error}</span><button className="icon-button" aria-label="Fechar aviso de erro" onClick={() => setError('')}><X size={17} /></button></div>}{toast && <div className="feedback success" role="status"><CircleCheck size={19} /><span>{toast}</span><button className="icon-button" aria-label="Fechar confirmação" onClick={() => setToast('')}><X size={17} /></button></div>}</>;
  if (loading) return <main className="startup-state"><span className="brand-symbol">p</span><h1>Abrindo seu espaço</h1><p role="status"><LoaderCircle size={18} className="spinner" />Preparando o armazenamento local…</p></main>;
  if (!snapshot) return <main className="startup-state"><CircleAlert size={32} /><h1>Não foi possível iniciar</h1><p role="alert">{error}</p><Button onClick={() => setAttempt(value => value + 1)}>Tentar novamente<ArrowRight size={17} /></Button></main>;
  if (!snapshot.preferences.onboarding_complete) return <><Onboarding snapshot={snapshot} busy={busy} onComplete={async payload => Boolean(await run('setup.save', payload, 'Seu espaço está pronto.'))} />{feedback}</>;
  const props = { snapshot, run, busy, error };
  return <div className={`app-shell ${page==='reconciliations'?'workflow-immersive':''}`}><a className="skip-link" href="#conteudo">Ir para o conteúdo</a>
    <NavigationMenu items={navigation} active={page} onNavigate={navigate} />
    <div className="main-column">
      <main ref={content} id="conteudo" className="workspace-content" tabIndex={-1} aria-busy={busy}>
        {page === 'overview' && <Dashboard {...props} navigate={navigate} />}
        {page === 'assistant' && <Assistant onOpenWorkflow={id=>{navigate('reconciliations');setWorkflowId(id);}} />}
        {page === 'reconciliations' && <Suspense fallback={<p role="status">Abrindo automação…</p>}><WorkflowView {...props} initialRunId={workflowId} onConfigure={navigate} /></Suspense>}
        {page === 'connectors' && <Connectors {...props} onOpenDocuments={()=>navigate('documents')} />}
        {page === 'documents' && <Repositories {...props} onConfigure={()=>navigate('connectors')} />}
        {page === 'fiscal' && <Fiscal {...props} />}
        {page === 'vault' && <Vault {...props} />}
        {page === 'settings' && <Settings key={snapshot.preferences.revision} {...props} />}
      </main>
    </div>{feedback}
  </div>;
}
