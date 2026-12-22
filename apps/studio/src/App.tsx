import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, ChevronDown, CircleAlert, CircleCheck, CircleHelp, Database, FolderOpen, House, KeyRound, LoaderCircle, Menu, PlugZap, Settings2, ShieldCheck, Workflow, X } from 'lucide-react';
import Dashboard from './Dashboard';
import Connectors from './Connectors';
import Vault from './Vault';
import Settings from './Settings';
import Onboarding from './Onboarding';
import Repositories from './Repositories';
import Fiscal from './Fiscal';
const WorkflowView=lazy(()=>import('./Workflow'));
import { Button } from './components';
import { request, type Snapshot } from './types';

type Page = 'overview' | 'reconciliations' | 'connectors' | 'documents' | 'fiscal' | 'vault' | 'settings';
const navigation = [{ id: 'overview', label: 'Visão geral', icon: House }, { id: 'reconciliations', label: 'Conciliações', icon: Workflow },
  { id: 'connectors', label: 'Integrações', icon: PlugZap }, { id: 'documents', label: 'Documentos', icon: FolderOpen }, { id: 'fiscal', label: 'Documentos fiscais', icon: Database }, { id: 'vault', label: 'Cofre de credenciais', icon: KeyRound }, { id: 'settings', label: 'Configurações', icon: Settings2 }] as const;

export default function App() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [page, setPage] = useState<Page>('overview');
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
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
    setPage(next); setMenuOpen(false); setError(''); setToast('');
    content.current?.focus({ preventScroll: true });
  }

  const feedback = <>{error && <div className="feedback error" role="alert"><CircleAlert size={19} /><span>{error}</span><button className="icon-button" aria-label="Fechar aviso de erro" onClick={() => setError('')}><X size={17} /></button></div>}{toast && <div className="feedback success" role="status"><CircleCheck size={19} /><span>{toast}</span><button className="icon-button" aria-label="Fechar confirmação" onClick={() => setToast('')}><X size={17} /></button></div>}</>;
  if (loading) return <main className="startup-state"><span className="brand-symbol">p</span><h1>Abrindo seu espaço</h1><p role="status"><LoaderCircle size={18} className="spinner" />Preparando o armazenamento local…</p></main>;
  if (!snapshot) return <main className="startup-state"><CircleAlert size={32} /><h1>Não foi possível iniciar</h1><p role="alert">{error}</p><Button onClick={() => setAttempt(value => value + 1)}>Tentar novamente<ArrowRight size={17} /></Button></main>;
  if (!snapshot.preferences.onboarding_complete) return <><Onboarding snapshot={snapshot} busy={busy} onComplete={async payload => Boolean(await run('setup.save', payload, 'Seu espaço está pronto.'))} />{feedback}</>;
  const props = { snapshot, run, busy, error };
  const activeLabel = navigation.find(item => item.id === page)?.label;
  return <div className={`app-shell ${page==='reconciliations'?'workflow-immersive':''}`}><a className="skip-link" href="#conteudo">Ir para o conteúdo</a>
    {menuOpen && <button className="sidebar-backdrop" aria-label="Fechar navegação" onClick={() => setMenuOpen(false)} />}
    <aside className={`sidebar ${menuOpen ? 'is-open' : ''}`}><div className="sidebar-brand"><span className="brand-symbol" aria-hidden="true">p</span><span>Pari<small>Conciliação com clareza</small></span><button className="icon-button mobile-menu-close" aria-label="Fechar menu" onClick={() => setMenuOpen(false)}><X size={19} /></button></div>
      <button className="workspace-picker" onClick={() => navigate('settings')}><span className="workspace-avatar">{snapshot.preferences.workspace_name.slice(0, 1).toLocaleUpperCase('pt-BR')}</span><span><strong>{snapshot.preferences.workspace_name}</strong><small>Meu espaço de trabalho</small></span><ChevronDown size={15} /></button>
      <nav aria-label="Navegação principal">{navigation.map(({ id, label, icon: Icon }) => <button key={id} className={`nav-item ${page === id ? 'active' : ''}`} aria-current={page === id ? 'page' : undefined} onClick={() => navigate(id)}><Icon size={19} /><span>{label}</span>{id === 'connectors' && snapshot.instances.length > 0 && <small>{snapshot.instances.length}</small>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="local-status"><span className="live-dot" /><span><strong>Ambiente local</strong><small>Seus dados ficam com você</small></span><ShieldCheck size={18} /></div><button className="sidebar-help" onClick={() => navigate('settings')}><CircleHelp size={18} />Preferências e versão<ArrowRight size={15} /></button><div className="sidebar-version">Pari Studio <span>{snapshot.native.version}</span></div></div>
    </aside>
    <div className="main-column">{page!=='reconciliations'&&<header className="topbar"><button className="icon-button mobile-menu" aria-label="Abrir navegação" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}><Menu size={21} /></button><div className="breadcrumb"><span>Seu espaço</span><span>/</span><strong>{activeLabel}</strong></div><div className="topbar-context">{snapshot.dashboard.synthetic && <span className="pill demo-pill">Demonstração</span>}<span className="local-label"><Database size={14} />Neste computador</span><span className="header-avatar" aria-label={`Espaço ${snapshot.preferences.workspace_name}`}>{snapshot.preferences.workspace_name.slice(0, 1).toLocaleUpperCase('pt-BR')}<Check size={9} /></span></div></header>}
      <main ref={content} id="conteudo" className="workspace-content" tabIndex={-1} aria-busy={busy}>
        {page === 'overview' && <Dashboard {...props} navigate={navigate} />}
        {page === 'reconciliations' && <Suspense fallback={<p role="status">Abrindo automação…</p>}><WorkflowView {...props} onConfigure={navigate} onOpenNavigation={()=>setMenuOpen(true)} /></Suspense>}
        {page === 'connectors' && <Connectors {...props} />}
        {page === 'documents' && <Repositories {...props} />}
        {page === 'fiscal' && <Fiscal {...props} />}
        {page === 'vault' && <Vault {...props} />}
        {page === 'settings' && <Settings key={snapshot.preferences.revision} {...props} />}
      </main>
    </div>{feedback}
  </div>;
}
