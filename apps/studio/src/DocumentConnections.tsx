import {useEffect,useState} from 'react';
import IntegrationLogo from './IntegrationLogo';
import FolderRegistration from './FolderRegistration';
import CloudRepositories from './CloudRepositories';
import {Button,Dialog} from './components';
import {request,type PageProps} from './types';
import './documents-layout.css';
type Repository={id:string;label:string;provider?:string;enabled:boolean;access_mode?:string};
export default function DocumentConnections({onOpen,onCount,...props}:PageProps&{onOpen?:()=>void;onCount?:(count:number)=>void}){
 const [repos,setRepos]=useState<Repository[]>([]);const [selected,setSelected]=useState('');const [revision,setRevision]=useState(0);const [cloudCount,setCloudCount]=useState(0);const [error,setError]=useState('');
 useEffect(()=>{let active=true;const load=()=>void request<{repositories:Repository[]}>('repository.list').then(v=>{if(active){setRepos(v.repositories);setError('');}}).catch(()=>{if(active)setError('Não foi possível atualizar as pastas.');});load();const timer=setInterval(load,2500);return()=>{active=false;clearInterval(timer);};},[revision]);
 const visible=repos.filter(r=>r.enabled&&r.provider!=='microsoft365');const hiddenCloud=repos.filter(r=>!r.enabled&&r.provider==='microsoft365').map(r=>r.id);const item=visible.find(r=>r.id===selected);
 useEffect(()=>{onCount?.(visible.length+cloudCount);},[visible.length,cloudCount,onCount]);
 return <>
  <div className="document-source-actions"><h2>Pastas de documentos</h2><FolderRegistration run={props.run} busy={props.busy} onSaved={()=>setRevision(v=>v+1)}/></div>
  {error&&<p role="alert" className="field-error">{error}</p>}
  <div className="connector-list repository-connections">{visible.map(r=><article className="panel connector-instance" key={r.id}><IntegrationLogo name={r.label+' '+r.provider} kind="repository"/><h2>{r.label}</h2><p>Fonte configurada</p><Button variant="secondary" onClick={()=>setSelected(r.id)}>Detalhes de {r.label}</Button></article>)}</div>
  {item&&<Dialog drawer title={item.label} onClose={()=>setSelected('')}><IntegrationLogo name={item.label+' '+item.provider} kind="repository" size={52}/><p>O acesso será conferido durante a consulta.</p><p>Uso: {item.access_mode==='output'?'Saída':item.access_mode==='both'?'Entrada e saída':'Entrada'}</p>{onOpen&&<Button onClick={()=>{setSelected('');onOpen();}}>Abrir documentos</Button>}</Dialog>}
  <CloudRepositories {...props} hiddenIds={hiddenCloud} onCount={setCloudCount}/>
 </>;
}
