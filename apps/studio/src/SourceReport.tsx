import {useState} from 'react';
import IntegrationLogo from './IntegrationLogo';
type Source={id:string;label:string;kind:string;progress:Record<string,string|number>};
export default function SourceReport({sources,done,status,confirmations,onResolve}:{sources:Source[];done:Set<string>;status:(n:Source)=>string;confirmations:number;onResolve:(id:string)=>void}){
 const [filter,setFilter]=useState('all');const [query,setQuery]=useState('');
 const normalize=(s:string)=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const rows=sources.filter(s=>(filter==='all'||(filter==='done')===done.has(s.id))&&normalize(s.label).includes(normalize(query)));
 return <section className="source-report" aria-label="Relatório do levantamento"><dl><div><dt>Fontes concluídas</dt><dd>{sources.filter(s=>done.has(s.id)).length} de {sources.length}</dd></div><div><dt>Documentos preparados</dt><dd>{sources.reduce((v,s)=>v+(typeof s.progress.documents==='number'?s.progress.documents:0),0)}</dd></div><div><dt>Confirmações pendentes</dt><dd>{confirmations}</dd></div></dl>
  <div className="source-report-tools">{[['all','Todas'],['pending','Pendentes'],['done','Concluídas']].map(([id,label])=><button key={id} aria-pressed={filter===id} onClick={()=>setFilter(id)}>{label}</button>)}<label><span className="sr-only">Buscar fonte</span><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Buscar fonte"/></label></div>
  <div className="table-scroll"><table><thead><tr><th>Fonte</th><th>Situação</th><th>Documentos</th><th>Ação</th></tr></thead><tbody>{rows.map(s=><tr key={s.id}><td><span className="source-report-name"><IntegrationLogo name={s.label} kind={s.kind} size={28}/>{s.label}</span></td><td>{done.has(s.id)?'Concluída':status(s)}</td><td>{s.progress.documents??'—'}</td><td><button onClick={()=>onResolve(s.id)}>{done.has(s.id)?'Ver detalhes':'Resolver'}</button></td></tr>)}</tbody></table></div>{!rows.length&&<p>Nenhuma fonte corresponde ao filtro.</p>}
 </section>;
}
