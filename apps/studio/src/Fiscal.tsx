import { useEffect, useState } from 'react';
import { FileText, RefreshCw } from 'lucide-react';
import { Button, Dialog, Notice } from './components';
import { request, type PageProps } from './types';

type Company = { external_id: string; name: string; tax_id:string; eligible: boolean; valid_until: string | null };
type Binding = { id: string; source_instance_id: string; company_code: string; valid_until: string; uf: string; available: boolean };
type Status = { runtime_available: boolean; bindings: Binding[]; message?: string };
type Job = { id: string; state: string; error_code: string | null; status_code: string | null; response_id?: string | null };
type Document = { id: string; kind: string; issued_on: string | null; total_minor: number | null; fiscal_key: string; sha256: string; identity_state: string; accounting_scope?:string; access_roles?:string[] };
type View = { jobs: Job[]; documents: Document[]; cursor: { next_allowed: string; last_nsu: string; max_nsu: string | null; server_nsu?: string | null } | null; period_complete: boolean; coverage_gaps?: {from_nsu:string;to_nsu:string}[]; next_cursor?:string|null; limit?:number };
const STATES: Record<string,string> = { queued:'Na fila',running:'Consultando',succeeded:'Consulta recebida',blocked:'Revisão necessária',cooldown:'Aguardar intervalo',interrupted:'Consulta interrompida' };
const KINDS: Record<string,string> = {summary:'Resumo NF-e',invoice:'XML completo NF-e',event:'Evento NF-e','event-summary':'Resumo de evento'};
const ERRORS: Record<string,string> = {CERTIFICATE_BINDING_REQUIRED:'Vincule um certificado válido.',FISCAL_TRANSPORT_FAILED:'A consulta não retornou. Confira a rede e aguarde o intervalo antes de tentar novamente.',CURRENT_COMPANY_ELIGIBILITY_REQUIRED:'Atualize a atividade da empresa.',FISCAL_DOCUMENT_UNSUPPORTED:'Foi recebido um formato ainda não suportado; a sequência foi preservada para revisão.',FISCAL_DOCUMENT_COMPANY_MISMATCH:'O XML não pertence à empresa selecionada.'};
const today = () => new Date().toLocaleDateString('en-CA');
const formatMinor = (value:number) => {
  if(!Number.isSafeInteger(value)||value<0)return 'Revisar valor';
  const minor=BigInt(value);
  const major=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:0,maximumFractionDigits:0}).format(minor/100n);
  return `${major},${(minor%100n).toString().padStart(2,'0')}`;
};

export default function Fiscal({snapshot,run,busy}:PageProps) {
  const sources=snapshot.instances.filter(i=>i.connector_id==='alterdata.postgres'&&i.enabled);
  const [source,setSource]=useState(sources[0]?.id||'');const [company,setCompany]=useState('');
  const [companies,setCompanies]=useState<Company[]>([]);const [status,setStatus]=useState<Status|null>(null);
  const [view,setView]=useState<View|null>(null);const [error,setError]=useState('');const [authorized,setAuthorized]=useState(false);
  const [from,setFrom]=useState(()=>today().slice(0,7)+'-01');const [to,setTo]=useState(today);
  const [open,setOpen]=useState(false);const [uf,setUf]=useState('GO');const [password,setPassword]=useState('');
  const [useWorkbook,setUseWorkbook]=useState(false);const [workbookPassword,setWorkbookPassword]=useState('');
  const [sheet,setSheet]=useState('');const [identityColumn,setIdentityColumn]=useState('CNPJ');const [passwordColumn,setPasswordColumn]=useState('SENHA');
  const [clock,setClock]=useState(Date.now());
  const [acknowledgeGap,setAcknowledgeGap]=useState(false);
  const [documentCursor,setDocumentCursor]=useState<string|null>(null);
  const [pageHistory,setPageHistory]=useState<(string|null)[]>([]);
  useEffect(()=>{setDocumentCursor(null);setPageHistory([]);},[source,company,from,to]);
  const scope={source_instance_id:source,company_code:company};
  const current=companies.some(c=>c.external_id===company&&/^\d{14}$/.test(c.tax_id)&&c.eligible&&c.valid_until&&Date.parse(c.valid_until)>clock);
  const binding=status?.bindings.find(b=>b.source_instance_id===source&&b.company_code===company&&b.available);
  useEffect(()=>{setAcknowledgeGap(false);},[source,company,view?.cursor?.server_nsu]);
  const refresh=async()=>{
    try{
      setStatus(await request<Status>('fiscal.status'));
      if(source&&company&&current)setView(await request<View>('fiscal.snapshot',{...scope,period_from:from,period_to:to,...(documentCursor?{before_nsu:documentCursor}:{})}));
      setError('');
    }catch(e){setError(e instanceof Error?e.message:'Não foi possível atualizar a área fiscal.');}
  };
  useEffect(()=>{let active=true;request<Status>('fiscal.status').then(r=>{if(active)setStatus(r);}).catch(()=>{if(active)setError('Não foi possível consultar o módulo fiscal.');});return()=>{active=false;};},[]);
  useEffect(()=>{let active=true;setCompany('');setView(null);setAuthorized(false);if(source)request<{companies:Company[]}>('source.companies',{id:source}).then(r=>{if(active)setCompanies(r.companies);}).catch(()=>{if(active)setCompanies([]);});return()=>{active=false;};},[source]);
  useEffect(()=>{let active=true;setView(null);setAuthorized(false);if(!current)return;
    const load=()=>request<View>('fiscal.snapshot',{source_instance_id:source,company_code:company,period_from:from,period_to:to,...(documentCursor?{before_nsu:documentCursor}:{})}).then(r=>{if(active)setView(r);}).catch(e=>{if(active)setError(e instanceof Error?e.message:'Não foi possível consultar a fila.');});
    void load();const timer=window.setInterval(()=>{setClock(Date.now());void load();},3500);return()=>{active=false;window.clearInterval(timer);};
  },[source,company,from,to,current,documentCursor]);
  const close=()=>{setOpen(false);setPassword('');setWorkbookPassword('');};
  return <>
    <div className="page-heading"><div><h1>Documentos fiscais</h1><p>Consulte documentos distribuídos pela SEFAZ e acompanhe a cobertura.</p></div><Button variant="secondary" disabled={busy} onClick={()=>void refresh()}><RefreshCw size={16}/>Atualizar</Button></div>
    {error&&<p role="alert" className="field-error">{error}</p>}
    {status&&!status.runtime_available&&<Notice kind="warning">{status.message}</Notice>}
    <Notice>Esta etapa consulta NF-e por distribuição de NSU, para empresas com CNPJ e certificado A1. A SEFAZ pode fornecer resumos, eventos ou XMLs completos, dentro da disponibilidade do serviço. O filtro de período organiza os resultados recebidos; não recupera um histórico mensal completo.</Notice>
    <section className="panel documents-panel fiscal-panel"><div className="panel-heading"><h2>Empresa e período</h2></div><div className="form-grid">
      <label>Fonte das empresas<select value={source} onChange={e=>setSource(e.target.value)}><option value="">Selecione uma conexão</option>{sources.map(s=><option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
      <label>Empresa da consulta fiscal<select value={company} onChange={e=>{setCompany(e.target.value);setAuthorized(false);}}><option value="">Selecione uma empresa ativa com CNPJ</option>{companies.filter(c=>/^\d{14}$/.test(c.tax_id)&&c.eligible&&c.valid_until&&Date.parse(c.valid_until)>clock).map(c=><option key={c.external_id} value={c.external_id}>{c.external_id} · {c.name}</option>)}</select></label>
      <label>Início do período<input type="date" value={from} max={to} onChange={e=>setFrom(e.target.value)}/></label>
      <label>Fim do período<input type="date" value={to} min={from} max={today()} onChange={e=>setTo(e.target.value)}/></label>
    </div><div className="button-row"><Button variant="secondary" disabled={busy||!source} onClick={async()=>{if(await run('source.provider.refresh',{id:source})){const r=await request<{companies:Company[]}>('source.companies',{id:source});setCompanies(r.companies);setClock(Date.now());}}}>Atualizar empresas ativas</Button>
      <Button disabled={busy||!current||!status?.runtime_available} onClick={()=>setOpen(true)}>Vincular certificado A1</Button>
      {binding&&<><span>Certificado válido até {new Date(binding.valid_until).toLocaleDateString('pt-BR')} · {binding.uf}</span><Button variant="quiet" disabled={busy} onClick={async()=>{if(await run('fiscal.certificate.revoke',{id:binding.id}))await refresh();}}>Revogar certificado</Button></>}
    </div></section>
    {current&&<section className="panel documents-panel fiscal-panel"><div className="panel-heading"><h2>Consulta autorizada</h2></div>
      <label className="checkbox-row"><input type="checkbox" checked={authorized} onChange={e=>setAuthorized(e.target.checked)}/>Tenho autorização para consultar os documentos fiscais desta empresa na SEFAZ.</label>
      <p>A consulta usa o próximo NSU registrado e não realiza emissão, cancelamento ou manifestação. Resumos e eventos ficam identificados separadamente.</p>
      {view?.cursor&&<p>Último NSU: {view.cursor.last_nsu}. Próxima consulta permitida: {new Date(view.cursor.next_allowed).toLocaleString('pt-BR')}.</p>}
      {view?.cursor?.server_nsu&&<Notice kind="warning"><p>A SEFAZ informou a sequência {view.cursor.server_nsu}, já consultada por outro sistema. Para continuar daqui, registre que os documentos anteriores não foram conferidos pelo Pari. O intervalo obrigatório será mantido.</p>
        <label className="checkbox-row"><input type="checkbox" checked={acknowledgeGap} onChange={e=>setAcknowledgeGap(e.target.checked)}/>Reconheço que o histórico anterior permanece sem comprovação no Pari.</label>
        <Button variant="secondary" disabled={busy||!acknowledgeGap} onClick={async()=>{if(await run('fiscal.cursor.adopt',{...scope,acknowledge_history_gap:true})){setAcknowledgeGap(false);await refresh();}}}>Usar sequência informada pela SEFAZ</Button>
      </Notice>}
      {Boolean(view?.coverage_gaps?.length)&&<Notice kind="warning">Existe histórico consultado por outro sistema que ainda não foi verificado pelo Pari.</Notice>}
      <Button disabled={busy||!authorized||!binding||!from||!to||Boolean(view?.cursor&&Date.parse(view.cursor.next_allowed)>clock)} onClick={async()=>{
        const job=await run<{id:string}>('fiscal.queue',{...scope,period_from:from,period_to:to,authorized});
        if(job){await run('fiscal.start',{id:job.id},'Consulta iniciada. Acompanhe a fila fiscal.');await refresh();}
      }}>Consultar próximo lote</Button>
      {view?.jobs.map(j=><div className="notice" key={j.id}><FileText size={18}/><span>{STATES[j.state]||'Revisar consulta'}{j.status_code?` · Retorno SEFAZ ${j.status_code}`:''}{j.error_code?` · ${ERRORS[j.error_code]||'Confira certificado, acesso e formato recebido antes de retomar.'}`:''}
        {['blocked','interrupted'].includes(j.state)&&j.response_id&&<Button variant="secondary" disabled={busy||!current} onClick={()=>void run('fiscal.reprocess.start',{id:j.id},'Reprocessamento iniciado com os arquivos locais, sem consultar a SEFAZ.')}>Reprocessar lote salvo</Button>}{j.state==='queued'&&<Button variant="secondary" disabled={busy} onClick={()=>void run('fiscal.start',{id:j.id})}>Retomar consulta</Button>}</span></div>)}
    </section>}
    <section className="panel documents-panel fiscal-panel"><div className="panel-heading"><h2>Documentos recebidos</h2></div><Notice>Documentos acessíveis por autorização de terceiros ou transporte ficam identificados separadamente. A autorização de acesso não torna a nota uma operação contábil da empresa selecionada.</Notice><Notice kind="warning">Cobertura do período: ainda não comprovada. Os arquivos recebidos aguardam validação de assinatura e conciliação contábil.</Notice>
      {!view?.documents.length?<p>Nenhum documento recebido para este filtro. Isso não significa ausência de movimento.</p>:<div className="table-scroll"><table><thead><tr><th>Documento</th><th>Data</th><th>Valor</th><th>Vínculo contábil</th><th>Chave fiscal</th><th>Cópia</th></tr></thead><tbody>{view.documents.map(d=><tr key={d.id}><td>{KINDS[d.kind]||'Revisar formato'}</td><td>{d.issued_on||'Não informada'}</td><td>{d.total_minor===null?'Não informado':formatMinor(d.total_minor)}</td><td>{d.accounting_scope==='third-party-access-only'?'Documento de terceiros':d.accounting_scope==='selected-company'?'Emitente ou destinatário':'A confirmar'}</td><td><code>{d.fiscal_key}</code></td><td><Button variant="quiet" disabled={busy||!current} onClick={()=>void run('fiscal.document.export',{...scope,document_id:d.id},'Cópia do XML exportada.')}>Exportar XML</Button></td></tr>)}</tbody></table></div>}
      <div className="button-row"><Button variant="secondary" disabled={busy||!current||!pageHistory.length} onClick={()=>{setDocumentCursor(pageHistory[pageHistory.length-1]);setPageHistory(pageHistory.slice(0,-1));}}>Página anterior de documentos</Button>
        <Button variant="secondary" disabled={busy||!current||!view?.next_cursor} onClick={()=>{if(view?.next_cursor){setPageHistory([...pageHistory,documentCursor]);setDocumentCursor(view.next_cursor);}}}>Próxima página de documentos</Button></div>
    </section>
    {open&&<Dialog title="Vincular certificado da empresa" busy={busy} onClose={close}>
      <p>Selecione o arquivo A1 (.pfx ou .p12). O Pari conferirá o CNPJ e a validade antes de salvar uma cópia privada. A senha fica no Cofre deste computador.</p>
      <label>UF da empresa<select value={uf} onChange={e=>setUf(e.target.value)}>{'AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split(' ').map(v=><option key={v}>{v}</option>)}</select></label>
      <label className="checkbox-row"><input type="checkbox" checked={useWorkbook} onChange={e=>{setUseWorkbook(e.target.checked);setPassword('');}}/>Buscar a senha do certificado em uma planilha</label>
      {!useWorkbook?<label>Senha do certificado<input type="password" autoComplete="off" value={password} onChange={e=>setPassword(e.target.value)}/></label>:<>
        <label>Senha de abertura da planilha (se houver)<input type="password" autoComplete="off" value={workbookPassword} onChange={e=>setWorkbookPassword(e.target.value)}/></label>
        <label>Nome da aba (vazio usa a primeira)<input value={sheet} onChange={e=>setSheet(e.target.value)}/></label>
        <label>Coluna com o CNPJ<input value={identityColumn} onChange={e=>setIdentityColumn(e.target.value)}/></label>
        <label>Coluna com a senha do certificado<input value={passwordColumn} onChange={e=>setPasswordColumn(e.target.value)}/></label>
        <p>Use os nomes exatos dos cabeçalhos da primeira linha. O CNPJ deve estar como texto e aparecer em apenas uma linha. A senha de abertura não é salva.</p>
      </>}
      <div className="form-actions"><Button variant="quiet" disabled={busy} onClick={close}>Cancelar</Button><Button disabled={busy||!current} onClick={async()=>{
        const result=await run<{id?:string}>('fiscal.certificate.select',{...scope,uf,password,use_workbook:useWorkbook,workbook_password:workbookPassword,sheet,identity_column:identityColumn,password_column:passwordColumn});
        setPassword('');setWorkbookPassword('');if(result?.id){close();await refresh();}
      }}>Selecionar e validar certificado</Button></div>
    </Dialog>}
  </>;
}
