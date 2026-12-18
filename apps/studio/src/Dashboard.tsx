import { useState } from 'react';
import { ArrowDownLeft, ArrowRight, ArrowUpRight, Building2, Check, CircleHelp, FileCheck2, FileText, FlaskConical, FolderOpen, PlugZap, Search, ShieldCheck } from 'lucide-react';
import { Button, Dialog, EmptyState, Notice, Busy } from './components';
import { money, type PageProps, type Reconciliation } from './types';

export default function Dashboard({ snapshot, run, busy, error, full = false, navigate }: PageProps & { full?: boolean; navigate: (page: 'connectors' | 'settings') => void }) {
  const [query, setQuery] = useState('');
  const [detail, setDetail] = useState<Reconciliation | null>(null);
  const [validation, setValidation] = useState('');
  const [help, setHelp] = useState(false);
  const data = snapshot.dashboard;
  const rows = data.reconciliations.filter(row => row.company.toLocaleLowerCase('pt-BR').includes(query.toLocaleLowerCase('pt-BR')));
  let running = data.opening_minor ?? 0;
  const balances = [running, ...data.transactions.map(item => { running += item.amount_minor; return running; })];
  const maximum = Math.max(...balances, 1);
  const points = balances.map((value, index) => `${(index / Math.max(1, balances.length - 1)) * 440},${125 - (value / maximum) * 100}`).join(' ');

  async function validate() {
    const result = await run<{ message: string }>('demo.validate', {}, 'Exemplo sintético conferido.');
    if (result) setValidation(result.message);
  }

  return <>
    <div className="page-heading"><div><h1>{full ? 'Conciliações' : 'Visão geral'}</h1><p>{full ? 'Acompanhe os exemplos por empresa e competência.' : 'Seu trabalho contábil, organizado em um só lugar.'}</p></div><Button disabled={busy} onClick={() => navigate('connectors')}><PlugZap size={17} />Conectar fonte</Button></div>
    {!data.synthetic ? <section className="panel"><EmptyState icon={<FolderOpen size={30} />} title="Seu espaço está pronto para começar" actions={<><Button onClick={() => navigate('connectors')}><PlugZap size={16} />Adicionar uma conexão</Button><Button variant="secondary" disabled={busy} onClick={() => { void run('demo.load', {}, 'Demonstração sintética carregada.'); }}><FlaskConical size={16} />Explorar demonstração</Button></>}>
      Comece conhecendo a aplicação com dados sintéticos ou prepare suas conexões. Nenhuma fonte real é acessada nesta versão.
    </EmptyState></section> : <>
      {!full && <>
        <section className="workspace-hero" aria-labelledby="hero-title"><div className="hero-copy"><span className="pill blue"><FlaskConical size={14} />Ambiente de demonstração</span><h2 id="hero-title">Do movimento bancário<br />à conferência com evidências.</h2><p>Explore um fechamento de exemplo e veja como o Pari organiza empresas, movimentos e conferências.</p><Button variant="secondary" disabled={busy} onClick={() => { void validate(); }}>{busy ? <Busy>Conferindo…</Busy> : <><FileCheck2 size={17} />Conferir demonstração</>}</Button></div>
          <div className="balance-chart"><div className="chart-caption"><span>Saldo bancário do exemplo</span><span className="pill light">Janeiro {snapshot.preferences.default_year}</span></div><strong>{money(data.closing_minor ?? 0)}</strong><p>Saldo inicial de {money(data.opening_minor ?? 0)}</p><svg viewBox="0 0 440 145" role="img" aria-label="Evolução dos saldos dos cinco movimentos sintéticos"><path d="M0 125 H440 M0 75 H440 M0 25 H440" className="chart-grid" /><polygon points={`0,145 ${points} 440,145`} className="chart-area" /><polyline points={points} className="chart-line" /></svg><div className="chart-labels"><span>Saldo inicial</span><span>Cinco movimentos</span><span>Saldo final</span></div></div>
        </section>
        {validation && <Notice kind="success">{validation}</Notice>}
        <section className="metrics" aria-label="Resumo demonstrativo"><div><span className="metric-icon blue"><Building2 size={20} /></span><span><small>Empresas no exemplo</small><strong>{data.companies.length}<em>empresas sintéticas</em></strong></span></div><div><span className="metric-icon indigo"><FileText size={20} /></span><span><small>Movimentos do exemplo</small><strong>{data.transactions.length}<em>em janeiro</em></strong></span></div><div><span className="metric-icon green"><ShieldCheck size={20} /></span><span><small>Conexões habilitadas</small><strong>{snapshot.instances.filter(item => item.enabled).length}<em>instâncias locais</em></strong></span></div></section>
      </>}
      <div className={`overview-columns ${full ? 'single' : ''}`}>
        <section className="panel queue-panel"><div className="panel-heading"><div><h2>{full ? 'Empresas e competências' : 'Conciliações do exercício'}</h2><p>Exemplos de {snapshot.preferences.default_year}. Nenhuma escrituração real.</p></div><span className="count">{rows.length}</span></div>
          <label className="search-field"><Search size={17} aria-hidden="true" /><span className="sr-only">Buscar empresa</span><input placeholder="Buscar empresa" value={query} onChange={event => setQuery(event.target.value)} /></label>
          <div className="table-scroll"><table><thead><tr><th>Empresa</th><th>Competência</th><th>Situação do exemplo</th><th><span className="sr-only">Ações</span></th></tr></thead><tbody>{rows.map(row => <tr key={row.id}><td><div className="company-cell"><span className="company-avatar">{row.initials}</span><span><strong>{row.company}</strong><small>{row.records} movimentos sintéticos</small></span></div></td><td className="tabular">{row.period}</td><td><span className={`status ${row.state === 'ready' ? 'ready' : 'neutral'}`}>{row.state === 'ready' ? <FileCheck2 size={13} /> : <FolderOpen size={13} />}{row.label}</span></td><td><button className="icon-button row-action" aria-label={`Ver conciliação de ${row.company}`} onClick={() => { setDetail(row); setValidation(''); }}><ArrowUpRight size={18} /></button></td></tr>)}</tbody></table></div>
          {!rows.length && <p className="empty-search">Nenhuma empresa corresponde à busca.</p>}
          <div className="table-footer"><FlaskConical size={14} />Dados sintéticos para explorar a aplicação.</div>
        </section>
        {!full && <aside className="getting-started panel"><div className="panel-heading"><h2>Seu próximo passo</h2><CircleHelp size={18} className="muted-icon" /></div><p>Prepare seu ambiente no seu ritmo.</p><ol className="checklist"><li className="complete"><span><Check size={15} /></span><div><strong>Personalizar o espaço</strong><small>Nome e exercício configurados.</small></div></li><li className={snapshot.instances.length ? 'complete' : ''}><span>{snapshot.instances.length ? <Check size={15} /> : '2'}</span><div><strong>Adicionar uma fonte</strong><small>{snapshot.instances.length ? 'Conexão demonstrativa instalada.' : 'Conheça as conexões disponíveis.'}</small></div></li><li><span>3</span><div><strong>Conferir um exemplo</strong><small>Veja o motor local validar os saldos.</small></div></li></ol><Button variant="secondary" onClick={() => navigate('connectors')}>Configurar conexões<ArrowRight size={16} /></Button><button className="text-button" onClick={() => setHelp(true)}>Como o Pari funciona<ArrowUpRight size={14} /></button></aside>}
      </div>
    </>}
    <div className="privacy-footer"><ShieldCheck size={15} /><span>Seus arquivos e credenciais permanecem neste computador.</span><button className="text-button" onClick={() => setHelp(true)}>Sobre esta versão</button></div>
    {detail && <Dialog title={`${detail.company} · ${detail.period}`} onClose={() => setDetail(null)} wide busy={busy} error={error}><Notice>Esta é uma conciliação de demonstração. Não representa documentos, saldos ou escrituração de uma empresa real.</Notice>
      {detail.records ? <><div className="detail-balances"><div><span>Saldo inicial</span><strong>{money(data.opening_minor ?? 0)}</strong></div><div><span>Saldo final</span><strong>{money(data.closing_minor ?? 0)}</strong></div></div><div className="table-scroll"><table><thead><tr><th>Data</th><th>Movimento sintético</th><th className="number">Valor</th></tr></thead><tbody>{data.transactions.map(item => <tr key={item.id}><td className="tabular">{item.date.split('-').reverse().join('/')}</td><td><span className="transaction-description">{item.amount_minor > 0 ? <ArrowDownLeft size={15} /> : <ArrowUpRight size={15} />}{item.description}</span></td><td className={`number tabular ${item.amount_minor > 0 ? 'positive' : ''}`}>{money(item.amount_minor)}</td></tr>)}</tbody></table></div>{validation && <Notice kind="success">{validation}</Notice>}<div className="form-actions"><Button disabled={busy} onClick={() => { void validate(); }}>{busy ? <Busy>Conferindo…</Busy> : <><FileCheck2 size={17} />Conferir saldos do exemplo</>}</Button></div></> : <EmptyState icon={<FolderOpen size={26} />} title="Exemplo sem documentos">A ausência está explícita. Nenhum saldo foi estimado e nenhuma validação contábil foi declarada.</EmptyState>}
    </Dialog>}
    {help && <Dialog title="Conheça o Pari Studio" onClose={() => setHelp(false)}><p>O Pari está sendo construído para conectar fontes, conferir dados e entregar conciliações rastreáveis.</p><ul className="plain-list"><li>Esta versão já configura seu espaço, gerencia conexões demonstrativas e protege referências no cofre do sistema.</li><li>Os exemplos são sintéticos. O botão de conferência executa uma validação matemática local de saldos.</li><li>Conectores reais, coleta fiscal, fluxos completos e o assistente 3D serão entregues nas próximas sprints.</li></ul><Notice>Uma conferência de exemplo não equivale à aprovação de uma conciliação real.</Notice></Dialog>}
  </>;
}
