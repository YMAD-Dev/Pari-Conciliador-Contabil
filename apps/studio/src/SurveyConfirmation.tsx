import {useEffect,useState} from 'react';
import {Button,Dialog} from './components';
import FolderDiscovery,{type Discovery} from './FolderDiscovery';
import {request,type PageProps} from './types';

type Listing={folder_id:string;parent_id:string|null;folders:{id:string;name:string}[];resources:{name:string}[];next_cursor:string|null};
export default function SurveyConfirmation({value,runId,nodeId,repositoryId,companyName,sourceName,run,busy,error,onClose}:{value:Discovery;runId:string;nodeId:string;repositoryId:string;companyName:string;sourceName:string;run:PageProps['run'];busy:boolean;error:string;onClose:()=>void}){
 const [mapping,setMapping]=useState(false);const [folder,setFolder]=useState('');const [listing,setListing]=useState<Listing|null>(null);const [problem,setProblem]=useState('');const [loading,setLoading]=useState(false);const [rootAllowed,setRootAllowed]=useState(false);
 useEffect(()=>{if(['linked','absent'].includes(value.state))onClose();},[value.state,onClose]);
 useEffect(()=>{if(!mapping)return;let active=true;setLoading(true);setProblem('');setListing(null);setRootAllowed(false);void request<Listing>('repository.browse',{id:repositoryId,folder_id:folder,cursor:null}).then(v=>{if(active)setListing(v);}).catch(()=>{if(active)setProblem('Não foi possível abrir esta pasta. Confira o acesso e tente novamente.');}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[mapping,folder,repositoryId]);
 async function absent(){if(await run('workflow.folder.decide',{id:runId,node_id:nodeId,search_id:value.id,action:'absent',candidate_ids:[]},'Informação confirmada. As outras fontes continuam.'))onClose();}
 async function link(){if(listing&&await run('workflow.folder.map',{id:runId,node_id:nodeId,search_id:value.id,folder_id:listing.folder_id,allow_root:rootAllowed},'Pasta indicada. A coleta continuará no próximo checkpoint.'))onClose();}
 return <Dialog title={mapping?'Mapear documentos':value.state==='not_found'?'Confirmar informação':'Revisar fonte'} busy={busy} error={problem||error} onClose={onClose}><div className="survey-confirmation">
  <p className="survey-source-name">{sourceName}</p>
  {mapping?<><p>Escolha a pasta de <strong>{companyName}</strong>. A empresa e a fonte já estão selecionadas.</p>{loading&&<p role="status">Abrindo pasta…</p>}{listing&&<>
   <div className="survey-folder-heading"><Button variant="quiet" disabled={busy||listing.parent_id===null} onClick={()=>setFolder(listing.parent_id||'')}>Voltar uma pasta</Button><span>{listing.resources.length} arquivos nesta página</span></div>
   <ul className="survey-folder-list">{listing.folders.map(f=><li key={f.id}><Button variant="quiet" onClick={()=>setFolder(f.id)}>Abrir {f.name}</Button></li>)}</ul>
   {listing.next_cursor&&<Button variant="secondary" disabled={busy||loading} onClick={async()=>{setLoading(true);try{const next=await request<Listing>('repository.browse',{id:repositoryId,folder_id:listing.folder_id,cursor:listing.next_cursor});setListing({...next,folders:[...listing.folders,...next.folders],resources:[...listing.resources,...next.resources]});}catch{setProblem('Não foi possível ler a próxima página.');}finally{setLoading(false);}}}>Mais pastas</Button>}
   {listing.parent_id===null&&<label className="folder-candidate"><input type="checkbox" checked={rootAllowed} onChange={e=>setRootAllowed(e.target.checked)}/>Esta pasta principal é exclusiva de {companyName}.</label>}
   <Button disabled={busy||loading||listing.parent_id===null&&!rootAllowed} onClick={()=>void link()}>Usar esta pasta da empresa</Button>
  </>}</>:value.state==='not_found'?<><p>Não foram identificados dados de <strong>{companyName}</strong> em <strong>{sourceName}</strong>.</p><p>Confirme a informação ou indique onde estão os documentos. As outras fontes continuam sendo consultadas.</p><div className="button-row"><Button disabled={busy||value.decision_pending} onClick={()=>void absent()}>Confirmar informação</Button><Button variant="secondary" disabled={busy||value.decision_pending} onClick={()=>setMapping(true)}>Mapear documentos</Button></div></>:<FolderDiscovery value={value} runId={runId} nodeId={nodeId} companyName={companyName} sourceName={sourceName} run={run} busy={busy} onManual={()=>setMapping(true)}/>}
 </div></Dialog>;
}
