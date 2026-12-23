import { useState } from 'react';
import { ArrowRight, Check, FolderCheck, FlaskConical, LockKeyhole, ShieldCheck, ArrowLeft } from 'lucide-react';
import { Form, Button, Busy, Notice } from './components';
import type { Snapshot } from './types';

export default function Onboarding({ snapshot, busy, onComplete }: { snapshot: Snapshot; busy: boolean; onComplete: (payload: Record<string, unknown>) => Promise<boolean> }) {
  const [step, setStep] = useState(1);
  const [name, setName] = useState(snapshot.preferences.workspace_name);
  const [year, setYear] = useState(snapshot.preferences.default_year);
  const [mode, setMode] = useState('demo');
  const [error, setError] = useState('');
  function advance() {
    if (!name.trim() || name.trim().length > 80 || year < 2000 || year > new Date().getFullYear() + 1) { setError('Informe um nome e um exercício válidos para continuar.'); return; }
    setError(''); setStep(value => value + 1);
  }
  return <main className="onboarding">
    <div className="onboarding-brand"><span className="brand-symbol" aria-hidden="true">p</span><span>Pari</span></div>
    <div className="onboarding-layout">
      <aside className="welcome-panel"><span className="pill light"><ShieldCheck size={14} />Seu trabalho fica com você</span>
        <h1>Clareza em cada lançamento.</h1><p>Um espaço para conectar suas fontes, conferir os números e acompanhar cada conciliação.</p>
        <div className="welcome-ledger" aria-hidden="true"><div><span>Extrato bancário</span><Check size={18} /></div><div><span>Documentos e evidências</span><Check size={18} /></div><div><span>Conciliação com rastreabilidade</span><Check size={18} /></div></div>
        <p className="welcome-note">A configuração leva poucos passos. Você pode ajustar suas escolhas depois.</p>
      </aside>
      <section className="onboarding-form" aria-labelledby="onboarding-title">
        <ol className="stepper" aria-label="Etapas da configuração">{['Seu espaço', 'Como começar', 'Tudo pronto'].map((label, index) => <li key={label} className={step === index + 1 ? 'active' : step > index + 1 ? 'done' : ''} aria-current={step === index + 1 ? 'step' : undefined}><span>{step > index + 1 ? <Check size={14} /> : index + 1}</span>{label}</li>)}</ol>
        {step === 1 && <><h2 id="onboarding-title">Seu espaço, do seu jeito.</h2><p className="muted">Dê um nome ao seu ambiente e escolha o exercício inicial.</p>
          <Form onSubmit={event => { event.preventDefault(); advance(); }}>
            <label className="field">Nome do espaço<input autoFocus value={name} maxLength={80} required onChange={event => setName(event.target.value)} autoComplete="organization" /></label>
            <label className="field">Exercício inicial<input type="number" min={2000} max={new Date().getFullYear() + 1} value={year} required onChange={event => setYear(Number(event.target.value))} /></label>
            <Notice>Os dados serão salvos no armazenamento local do aplicativo, fora das pastas de documentos sincronizados.</Notice>
            {error && <p className="field-error" role="alert">{error}</p>}
            <div className="form-actions"><Button type="submit">Continuar<ArrowRight size={17} /></Button></div>
          </Form></>}
        {step === 2 && <><h2 id="onboarding-title">Como você quer começar?</h2><p className="muted">Explore com segurança ou prepare um espaço vazio.</p>
          <fieldset className="choice-group"><legend className="sr-only">Modo inicial</legend>
            <label className={`choice ${mode === 'demo' ? 'selected' : ''}`}><input type="radio" name="mode" value="demo" checked={mode === 'demo'} onChange={() => setMode('demo')} /><FlaskConical size={23} /><span><strong>Explorar uma demonstração</strong><small>Empresas, movimentos e exemplos inteiramente sintéticos. Nenhuma fonte real é acessada.</small></span></label>
            <label className={`choice ${mode === 'empty' ? 'selected' : ''}`}><input type="radio" name="mode" value="empty" checked={mode === 'empty'} onChange={() => setMode('empty')} /><FolderCheck size={23} /><span><strong>Começar com um espaço vazio</strong><small>Configure o ambiente antes de adicionar suas fontes. As integrações reais serão disponibilizadas nas próximas etapas.</small></span></label>
          </fieldset>
          <div className="form-actions split"><Button variant="quiet" onClick={() => setStep(1)}><ArrowLeft size={16} />Voltar</Button><Button onClick={advance}>Continuar<ArrowRight size={17} /></Button></div>
        </>}
        {step === 3 && <><h2 id="onboarding-title">Tudo pronto para começar.</h2><p className="muted">Confira suas escolhas antes de abrir o Pari.</p>
          <dl className="summary-list"><div><dt>Espaço</dt><dd>{name}</dd></div><div><dt>Exercício</dt><dd>{year}</dd></div><div><dt>Ambiente</dt><dd>{mode === 'demo' ? 'Demonstração sintética' : 'Espaço vazio'}</dd></div><div><dt>Armazenamento</dt><dd>Neste computador</dd></div></dl>
          <Notice kind={snapshot.native.vault_available ? 'success' : 'warning'}><strong><LockKeyhole size={15} />{snapshot.native.vault_available ? 'Cofre do sistema disponível' : 'Cofre do sistema indisponível'}</strong>{snapshot.native.vault_available ? 'Credenciais que você cadastrar depois serão protegidas pelo sistema operacional.' : 'Você pode explorar a aplicação, mas o cadastro de credenciais ficará bloqueado.'}</Notice>
          <div className="form-actions split"><Button variant="quiet" disabled={busy} onClick={() => setStep(2)}><ArrowLeft size={16} />Voltar</Button><Button disabled={busy} onClick={() => { void onComplete({ workspace_name: name, default_year: year, mode }); }}>{busy ? <Busy>Preparando espaço…</Busy> : <>Concluir configuração<ArrowRight size={17} /></>}</Button></div>
        </>}
      </section>
    </div>
    <footer className="onboarding-footer">Pari Studio <span>Sem conexão com sistemas externos nesta versão.</span></footer>
  </main>;
}
