import {useEffect,useState} from 'react';
import {Button,Notice} from './components';
import {request,type PageProps} from './types';

type Company={external_id:string;name:string;eligible:boolean;valid_until:string|null};
type Finding={rule_id:string;status:string;message:string;period:string|null;bank_account:string|null;fact_ids:string[]};
type Month={bank_account:string;period:string;status:string;balance_status:string;coverage:string[];opening_minor:number|null;closing_minor:number|null};
type Result={status:string;fact_count:number;duplicates_merged:number;conflicts:number;bank_movements:number;matched_bank_movements:number;findings:Finding[];months:Month[];limited:boolean;extractions:{document_id:string;status:string}[]};
type Run={id:string;state:string;processed:number;total:number;error_code:string|null;request:{years:number[]};result?:Result};
type View={runs:Run[];inputs:{id:string;name:string}[]};
const labels:Record<string,string>={PASS:'Comprovado',FAIL:'Divergência',PENDING:'Pendente',queued:'Na fila',running:'Conferindo',succeeded:'Conferência concluída',blocked:'Revisão necessária',interrupted:'Interrompida',FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS:'Congelado por ausência documental'};
const money=(v:number|null)=>v===null?'Não informado':Number.isSafeInteger(v)?`${v<0?'-':''}${(BigInt(Math.abs(v))/100n).toLocaleString('pt-BR')},${(BigInt(Math.abs(v))%100n).toString().padStart(2,'0')}`:'Revisar valor';

export default function Reconciliations({snapshot,run,busy}:PageProps){
 const sources=snapshot.instances.filter(i=>i.connector_id==='alterdata.postgres'&&i.enabled);
 const [source,setSource]=useState(sources[0]?.id||'');const [company,setCompany]=useState('');
 const [companies,setCompanies]=useState<Company[]>([]);const [years,setYears]=useState(String(snapshot.preferences.default_year));
 const [view,setView]=useState<View|null>(null);const [error,setError]=useState('');
 const scope={source_instance_id:source,company_code:company};
 useEffect(()=>{let active=true;setCompanies([]);setCompany('');setView(null);if(source)request<{companies:Company[]}>('source.companies',{id:source}).then(r=>{if(active)setCompanies(r.companies);}).catch(()=>{if(active)setError('Atualize o cadastro e a atividade da fonte em Integrações.');});return()=>{active=false;};},[source]);
 useEffect(()=>{
  let active=true;
  const refresh=()=>{if(company)void request<View>('engine.snapshot',{source_instance_id:source,company_code:company}).then(r=>{if(active){setView(r);setError('');}}).catch(()=>{if(active){setView(null);setError('Atualize a atividade da empresa em Integrações.');}});};
  setView(null);refresh();const timer=setInterval(refresh,1500);return()=>{active=false;clearInterval(timer);};
 },[source,company]);
 const eligible=(c:Company)=>c.eligible&&c.valid_until!==null&&Date.parse(c.valid_until)>Date.now();
 const active=companies.some(c=>c.external_id===company&&eligible(c));
 const queued=view?.runs.some(r=>['queued','running'].includes(r.state));
 async function start(){
  const tokens=years.split(/[,;\s]+/).filter(Boolean);
  if(tokens.some(y=>!/^\d{4}$/.test(y))){setError('Informe anos completos separados por vírgula.');return;}
  const selection=[...new Set(tokens.map(Number))].sort((a,b)=>a-b);
  if(!selection.length||selection.length>10){setError('Selecione de um a dez anos.');return;}
  const job=await run<{id:string}>('engine.queue',{...scope,years:selection});
  if(job)await run('engine.start',{id:job.id},'Conferência iniciada. Acompanhe os resultados abaixo.');
 }
 return <><div className="page-heading"><div><h1>Conciliação bancária</h1><p>Selecione a empresa e os exercícios para conferir as evidências disponíveis.</p></div></div>
  <Notice>A conferência usa os documentos preparados, os documentos fiscais recebidos e os arquivos adicionados aqui. A busca automática em todas as fontes conectadas ainda não está disponível.</Notice>
  {error&&<p role="alert" className="field-error">{error}</p>}
  <section className="panel documents-panel fiscal-panel"><div className="panel-heading"><h2>Nova conciliação</h2></div><div className="form-grid">
   <label>Fonte da empresa<select value={source} onChange={e=>setSource(e.target.value)}><option value="">Selecione uma fonte</option>{sources.map(s=><option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
   <label>Empresa para conciliar<select value={company} onChange={e=>setCompany(e.target.value)}><option value="">Selecione uma empresa ativa</option>{companies.filter(eligible).map(c=><option key={c.external_id} value={c.external_id}>{c.name}</option>)}</select></label>
   <label>Anos da conciliação<input className="engine-years" value={years} onChange={e=>setYears(e.target.value)} placeholder="2024, 2025"/></label>
  </div><p>As contas serão identificadas nas evidências. Cada arquivo deve identificar a empresa; valores e nomes semelhantes não comprovam correspondência.</p>
  <div className="button-row"><Button disabled={busy||!active||queued} onClick={()=>void start()}>Conciliar exercícios</Button>
  <Button variant="secondary" disabled={busy||!source} onClick={async()=>{if(await run('source.provider.refresh',{id:source})){const r=await request<{companies:Company[]}>('source.companies',{id:source});setCompanies(r.companies);}}}>Atualizar empresas ativas</Button>
  <Button variant="secondary" disabled={busy||!active} onClick={()=>void run('engine.input.select',scope,'Evidência adicionada à empresa selecionada.')}>Adicionar evidência</Button></div>
  {view?.inputs.length? <p>{view.inputs.length} arquivos adicionados. Documentos preparados e fiscais entram automaticamente na conferência.</p>:null}</section>
  {view?.runs.map(job=><section className="panel documents-panel fiscal-panel" key={job.id}><div className="panel-heading"><h2>{labels[job.state]||'Revisar execução'} · {job.request.years.join(', ')}</h2></div>
   <p role="status">{job.processed} de {job.total} documentos processados.</p>
   {job.error_code&&<Notice kind="warning">{job.error_code==='ENGINE_WORKER_ISOLATION_REQUIRED'?'O Windows não disponibilizou o isolamento necessário ao processamento documental.':'Não foi possível concluir esta execução. Confira a atividade da empresa e a integridade dos documentos.'}</Notice>}
   {job.state==='queued'&&<Button disabled={busy||!active} onClick={()=>void run('engine.start',{id:job.id})}>Iniciar conferência pendente</Button>}
   {job.result&&<><Notice kind={job.result.status==='FAIL'?'warning':'info'}>Resultado contábil: {labels[job.result.status]}. {job.result.matched_bank_movements} de {job.result.bank_movements} movimentos com correspondência; suporte documental e cobertura são conferidos separadamente.</Notice>
   <p>{job.result.fact_count} fatos; {job.result.duplicates_merged} repetições reunidas com suas origens; {job.result.conflicts} conflitos de versão.</p>
   <Button variant="secondary" disabled={busy||!active} onClick={()=>void run('engine.report.export',{...scope,id:job.id},'Relatório exportado com evidências e pendências.')}>Exportar relatório auditável</Button>
   <h3>Conferência por conta e mês</h3><div className="table-scroll"><table><thead><tr><th>Conta</th><th>Período</th><th>Abertura</th><th>Encerramento</th><th>Saldos</th><th>Resultado</th></tr></thead><tbody>{job.result.months.map(m=><tr key={m.bank_account+m.period}><td>{m.bank_account}</td><td>{m.period}</td><td>{money(m.opening_minor)}</td><td>{money(m.closing_minor)}</td><td>{labels[m.balance_status]}</td><td>{labels[m.status]}</td></tr>)}</tbody></table></div>
   <h3>Evidências e pendências</h3>{job.result.findings.map((f,i)=><p key={i}><strong>{labels[f.status]}{f.period?' · '+f.period:''}</strong> — {f.message}</p>)}
   {job.result.extractions.filter(e=>e.status!=='parsed').map(e=><p key={e.document_id}>Documento {e.document_id.slice(0,12)}: {e.status==='third-party'?'Acesso a documento de terceiros, sem atribuição à empresa.':e.status==='ocr-required'?'Necessita OCR; nenhuma informação contábil presumida.':'Leitura ou validação documental pendente.'}</p>)}
   {job.result.limited&&<Notice>A prévia detalha até 100 itens da execução mais recente. O relatório exportado contém todos os registros e localizadores.</Notice>}</>}
  </section>)}
 </>;
}
