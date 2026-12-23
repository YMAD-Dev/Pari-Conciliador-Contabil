import {useEffect,useId,useRef,useState} from 'react';
import {Bell,X} from 'lucide-react';
import './workflow-notifications.css';

type Confirmation={id:string;label:string;discovery?:{id:string;state:string}|null};
export default function WorkflowNotifications({runId,company,questions,onResolve}:{runId:string;company:string;questions:Confirmation[];onResolve:(id:string)=>void}){
 const panelId=useId();const panel=useRef<HTMLDivElement>(null);const seen=useRef(new Set<string>());
 const [expanded,setExpanded]=useState(false);const [unread,setUnread]=useState(false);const [announcement,setAnnouncement]=useState('');
 const signature=JSON.stringify(questions.map(q=>[q.id,q.discovery?.id,q.discovery?.state]));
 useEffect(()=>{
  const pending=JSON.parse(signature) as string[][];
  const fresh=pending.filter(parts=>!seen.current.has(JSON.stringify([runId,...parts])));
  pending.forEach(parts=>seen.current.add(JSON.stringify([runId,...parts])));
  setAnnouncement('');
  if(!pending.length){setUnread(false);return;}
  if(fresh.length){setUnread(true);setAnnouncement(`${fresh.length===1?'Nova confirmação pendente':'Novas confirmações pendentes'} · ${company}. Abra o sino para revisar.`);}
 },[runId,company,signature]);
 useEffect(()=>{if(!announcement)return;const timer=setTimeout(()=>setAnnouncement(''),8000);return()=>clearTimeout(timer);},[announcement]);
 const resolve=(id:string)=>{panel.current?.hidePopover();setAnnouncement('');onResolve(id);};
 return <div className="workflow-notifications">
  <button className={`workflow-notification-button ${unread?'has-unread':''}`} aria-label={`Notificações: ${questions.length} ${questions.length===1?'confirmação pendente':'confirmações pendentes'}`} title="Notificações" aria-expanded={expanded} aria-controls={panelId} popoverTarget={panelId}><Bell size={17} aria-hidden="true"/>{questions.length>0&&<span className="workflow-notification-count" aria-hidden="true">{questions.length>99?'99+':questions.length}</span>}</button>
  <div ref={panel} id={panelId} popover="auto" className="workflow-notification-panel" role="region" aria-label="Notificações de confirmação" onToggle={e=>{const showing=e.newState==='open';setExpanded(showing);if(showing){setUnread(false);setAnnouncement('');}}}>
   <h2>Notificações</h2><p>{company||'Conciliação'}</p>
   {questions.length?<ul>{questions.map(q=><li key={q.id}><button onClick={()=>resolve(q.id)}><Bell size={16} aria-hidden="true"/><span><strong>{q.label}</strong><small>Confirmação necessária · Revisar</small></span></button></li>)}</ul>:<p>Nenhuma confirmação pendente.</p>}
  </div>
  <div className="workflow-notification-announcement" role="status" aria-live="polite" aria-atomic="true">{announcement&&<><Bell size={18} aria-hidden="true"/><span>{announcement}</span><button aria-label="Dispensar notificação" onClick={()=>setAnnouncement('')}><X size={16}/></button></>}</div>
 </div>;
}
