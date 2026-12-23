import {useEffect,useState} from 'react';
import {Button} from './components';
import {request,type Run} from './types';
import './documents-layout.css';

type Job={id:string;resource_id:string;repository_label:string;company_code:string;state:string;attempts:number;error_code:string|null;lease_until?:string|null};
type Document={id:string;name:string|null;company_code:string;source_count:number;identity_state:string};
type Preparation={summary:{total:number;pending:number;succeeded:number;attention:number;documents:number};jobs:Job[];documents:Document[];queue_offset:number;document_offset:number;page_size:number};
const labels:Record<string,string>={queued:'Na fila',running:'Preparando',blocked:'Revisar acesso ou origem',failed:'Falhou',interrupted:'Interrompido'};
const errors:Record<string,string>={CURRENT_COMPANY_ELIGIBILITY_REQUIRED:'Atualize a atividade da empresa.',REPOSITORY_SOURCE_CHANGED:'O arquivo mudou. Selecione a versão atual.',REPOSITORY_ROOT_CHANGED:'Selecione novamente a pasta.',REPOSITORY_CREDENTIAL_CONTENT_BLOCKED:'Arquivo bloqueado por possível conteúdo de credenciais.'};
const nameOf=(path:string)=>path.replace(/\\/g,'/').split('/').pop()||path;
export default function DocumentPreparation({source,company,run,busy}:{source:string;company:string;run:Run;busy:boolean}){
 const [tab,setTab]=useState<'queue'|'documents'>('queue');const [queueOffset,setQueueOffset]=useState(0);const [documentOffset,setDocumentOffset]=useState(0);
 const [data,setData]=useState<Preparation|null>(null);const [error,setError]=useState('');const [revision,setRevision]=useState(0);const [clock,setClock]=useState(Date.now);
 useEffect(()=>{setQueueOffset(0);setDocumentOffset(0);},[source,company]);
 useEffect(()=>{let active=true;setData(null);const load=()=>void request<Preparation>('repository.preparation',{queue_offset:queueOffset,document_offset:documentOffset,page_size:10,...(source&&company?{source_instance_id:source,company_code:company}:{})}).then(v=>{if(active){setData(v);setClock(Date.now());setError('');if(v.queue_offset!==queueOffset)setQueueOffset(v.queue_offset);if(v.document_offset!==documentOffset)setDocumentOffset(v.document_offset);}}).catch(()=>{if(active)setError('Não foi possível atualizar a preparação. Tente novamente.');});load();const timer=setInterval(load,2500);return()=>{active=false;clearInterval(timer);};},[source,company,queueOffset,documentOffset,revision]);
 const summary=data?.summary;const total=summary?.total||0;const percent=total?Math.round((summary!.succeeded/total)*100):0;
 const offset=tab==='queue'?queueOffset:documentOffset;const amount=tab==='queue'?(summary?.pending||0):(summary?.documents||0);const setOffset=tab==='queue'?setQueueOffset:setDocumentOffset;
 const pageItems=tab==='queue'?(data?.jobs.length||0):(data?.documents.length||0);
 async function act(operation:string,id:string){if(await run(operation,{id}))setRevision(v=>v+1);}
 return <section className="panel documents-panel document-preparation" aria-label="Preparação de documentos">
  <div className="preparation-heading"><h2>Preparação</h2><span>{company?'Empresa selecionada':'Todas as empresas'}</span></div>
  {error&&<p role="alert" className="field-error">{error}<Button variant="quiet" onClick={()=>setRevision(v=>v+1)}>Tentar novamente</Button></p>}
  {summary?<><div className="preparation-counts"><span>Na fila <strong>{summary.pending}/{total}</strong></span><span>Preparados <strong>{summary.succeeded}/{total}</strong></span><span>{percent}%</span></div>
  <progress aria-label="Progresso da preparação" value={summary.succeeded} max={total||1}/>
  {summary.attention>0&&<p className="preparation-attention">{summary.attention} {summary.attention===1?'solicitação precisa':'solicitações precisam'} de revisão.</p>}
  {summary.succeeded!==summary.documents&&<small>Contagem por solicitações. Arquivos idênticos podem formar um único documento.</small>}</>:<p role="status">Atualizando preparação…</p>}
  <div className="tabs" role="tablist" aria-label="Listas de preparação" onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();const next=e.key==='Home'?'queue':e.key==='End'?'documents':tab==='queue'?'documents':'queue';setTab(next);document.getElementById(`preparation-${next}-tab`)?.focus();}}}>
   <button role="tab" id="preparation-queue-tab" aria-controls="preparation-items" aria-selected={tab==='queue'} tabIndex={tab==='queue'?0:-1} onClick={()=>setTab('queue')}>Fila {summary?`(${summary.pending})`:''}</button>
   <button role="tab" id="preparation-documents-tab" aria-controls="preparation-items" aria-selected={tab==='documents'} tabIndex={tab==='documents'?0:-1} onClick={()=>setTab('documents')}>Preparados {summary?`(${summary.documents})`:''}</button>
  </div>
  <div role="tabpanel" id="preparation-items" aria-labelledby={`preparation-${tab}-tab`} tabIndex={0}>
   <h3 className="sr-only">{tab==='queue'?'Fila de preparação':'Documentos preparados'}</h3>
   {data&&!(tab==='queue'?data.jobs:data.documents).length?<p>{tab==='queue'?'Nenhum arquivo na fila.':'Nenhum documento preparado.'}</p>:data&&<div className="table-scroll"><table><thead><tr><th>Documento</th>{!company&&<th>Empresa</th>}<th>{tab==='queue'?'Situação':'Origens'}</th><th>{tab==='queue'?'Ação':'Situação'}</th></tr></thead><tbody>
   {tab==='queue'?data.jobs.map(job=><tr key={job.id}><td title={job.resource_id}>{nameOf(job.resource_id)}<small>{job.repository_label}</small></td>{!company&&<td>{job.company_code}</td>}<td>{labels[job.state]||job.state}{job.error_code&&<small>{errors[job.error_code]||'Confira a origem antes de retomar.'}</small>}</td><td>{job.state==='queued'&&<Button disabled={busy} onClick={()=>void act('repository.queue.start',job.id)}>Executar preparação</Button>}{['failed','blocked','interrupted','running'].includes(job.state)&&job.attempts<3&&(job.state!=='running'||Boolean(job.lease_until&&Date.parse(job.lease_until)<=clock))&&!['REPOSITORY_SOURCE_CHANGED','REPOSITORY_CREDENTIAL_CONTENT_BLOCKED','REPOSITORY_ROOT_CHANGED','REPOSITORY_LINK_BLOCKED'].includes(job.error_code||'')&&<Button variant="quiet" disabled={busy} onClick={()=>void act('repository.job.retry',job.id)}>Retomar tarefa</Button>}</td></tr>):data.documents.map(doc=><tr key={doc.id}><td title={doc.name||undefined}>{doc.name?nameOf(doc.name):'Documento sem nome'}</td>{!company&&<td>{doc.company_code}</td>}<td>{doc.source_count}</td><td>{doc.identity_state==='storage_error'?'Revisar armazenamento':'Aguardando conferência'}</td></tr>)}
   </tbody></table></div>}
   {tab==='documents'&&<small>Preparado não significa identidade e competência conferidas.</small>}
   <div className="preparation-pagination"><span>{amount?`${offset+1}–${offset+pageItems}`:'0'} de {amount}</span><Button variant="quiet" disabled={!data||offset===0} onClick={()=>setOffset(Math.max(0,offset-10))}>Página anterior</Button><Button variant="quiet" disabled={!data||offset+10>=amount} onClick={()=>setOffset(offset+10)}>Próxima página</Button></div>
  </div>
 </section>;
}
