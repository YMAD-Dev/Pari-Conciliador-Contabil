import {useEffect,useState} from 'react';
import {Button,Notice} from './components';
import type {PageProps} from './types';

export type Discovery={id:string;state:string;decision_pending:boolean;pages:number;folders:number;documents:number;errors:string[];
 candidates:{id:string;name:string;location:string;reasons:string[];conflict:boolean}[]};

export default function FolderDiscovery({value,runId,nodeId,companyName,sourceName,run,busy,onManual}:{value:Discovery;runId:string;nodeId:string;companyName:string;sourceName:string;run:PageProps['run'];busy:boolean;onManual:()=>void}){
 const [chosen,setChosen]=useState<string[]>([]);const [absent,setAbsent]=useState(false);
 useEffect(()=>{setChosen([]);setAbsent(false);},[value.id]);
 const waiting=['choose','not_found','incomplete'].includes(value.state);
 async function decide(action:string){await run('workflow.folder.decide',{id:runId,node_id:nodeId,search_id:value.id,action,candidate_ids:action==='select'?chosen:[]},'Decisão registrada. O fluxo continuará do checkpoint.');}
 return <section className="folder-discovery" aria-label="Localização da pasta da empresa"><h3>Localização automática</h3>
  <dl className="discovery-context"><dt>Empresa</dt><dd>{companyName}</dd><dt>Fonte consultada</dt><dd>{sourceName}</dd></dl>
  <p>{value.folders} pastas e {value.documents} documentos de identificação conferidos.</p>
  {value.state==='searching'&&<Notice kind="info">Pesquisando nesta fonte. Você pode escolher uma opção encontrada enquanto a busca continua.</Notice>}
  {value.state==='choose'&&<Notice kind="info">Encontrei opções. Quais destas pastas pertencem à empresa?</Notice>}
  {value.state==='not_found'&&<Notice kind="warning">Não encontrei pasta de {companyName} em {sourceName}. Você confirma que ela não tem pasta aqui? Esta confirmação vale somente para esta fonte; Alterdata, Nibo e outras pastas continuam sendo consultados.</Notice>}
  {value.state==='incomplete'&&<Notice kind="warning">A busca ficou incompleta. Confira as opções ou tente novamente. Falta de acesso não comprova ausência.</Notice>}
  {value.state==='linked'&&<Notice kind="info">Pasta vinculada. A identidade e a cobertura dos documentos são conferidas separadamente.</Notice>}
  {value.state==='absent'&&<Notice kind="info">Você confirmou que {companyName} não tem pasta em {sourceName}. As outras fontes continuam no fluxo. Esta decisão vale por sete dias e pode ser revista.</Notice>}
  {value.errors.map((message,i)=><p key={i} className="field-error">{message}</p>)}
  {value.candidates.length>0&&<fieldset disabled={busy||value.decision_pending||value.state==='linked'||value.state==='absent'}><legend>Pastas encontradas</legend>{value.candidates.map(c=><label key={c.id} className="folder-candidate"><input type="checkbox" checked={chosen.includes(c.id)} disabled={c.conflict} onChange={e=>setChosen(old=>e.target.checked?[...old,c.id]:old.filter(id=>id!==c.id))}/><span><strong>{c.name}</strong><small>{c.location}</small>{c.reasons.map((reason,i)=><small key={i}>{reason}</small>)}{c.conflict&&<small>Já vinculada a outra empresa. Revise o vínculo em Documentos.</small>}</span></label>)}</fieldset>}
  {value.decision_pending?<p role="status">Decisão registrada. Aguardando o checkpoint da etapa; se o fluxo estiver pausado, clique em Retomar.</p>:<div className="folder-discovery-actions">
   {(waiting||value.state==='searching')&&value.candidates.some(c=>!c.conflict)&&<Button disabled={busy||!chosen.length} onClick={()=>void decide('select')}>Usar pastas selecionadas</Button>}
   {['choose','not_found','searching'].includes(value.state)&&!value.errors.length&&<><label className="folder-candidate"><input type="checkbox" checked={absent} onChange={e=>setAbsent(e.target.checked)}/><span>Confirmo: {companyName} não tem pasta em {sourceName}.</span></label><Button variant="secondary" disabled={busy||!absent} onClick={()=>void decide('absent')}>Confirmar ausência nesta fonte</Button></>}
   {value.state!=='linked'&&<Button variant="secondary" disabled={busy} onClick={()=>void decide('rescan')}>Pesquisar novamente</Button>}
   <Button variant="quiet" onClick={onManual}>Indicar uma pasta em Documentos</Button>
  </div>}
 </section>;
}
