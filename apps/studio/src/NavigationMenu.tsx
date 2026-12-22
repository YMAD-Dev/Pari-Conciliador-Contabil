import {useEffect,useRef,useState} from 'react';
import {Menu,Navigation,type LucideIcon} from 'lucide-react';
import './navigation-menu.css';

export type NavigationItem<T extends string>={id:T;label:string;icon:LucideIcon};

/** Shared capsule navigation, adapted from the local navigation_menu reference. */
export default function NavigationMenu<T extends string>({items,active,onNavigate}:{items:readonly NavigationItem<T>[];active:T;onNavigate:(page:T)=>void}){
 const [compact,setCompact]=useState(()=>window.matchMedia('(max-width: 800px)').matches);
 const [expanded,setExpanded]=useState(()=>!window.matchMedia('(max-width: 800px)').matches);
 const root=useRef<HTMLElement>(null);const toggle=useRef<HTMLButtonElement>(null);
 const last=useRef(0);const collapsedAt=useRef(0);const automaticCollapse=useRef(false);
 useEffect(()=>{
  const media=window.matchMedia('(max-width: 800px)');
  const resize=()=>{automaticCollapse.current=false;if(media.matches&&root.current?.contains(document.activeElement))toggle.current?.focus({preventScroll:true});setCompact(media.matches);setExpanded(!media.matches);};
  media.addEventListener('change',resize);return()=>media.removeEventListener('change',resize);
 },[]);
 useEffect(()=>{
  setExpanded(!compact);last.current=0;collapsedAt.current=0;automaticCollapse.current=false;
 },[active,compact]);
 useEffect(()=>{
  function scroll(event:Event){
   const target=event.target;
   if(target instanceof Element&&root.current?.contains(target))return;
   const y=target instanceof HTMLElement?target.scrollTop:window.scrollY;
   if(y>last.current&&y>150&&expanded&&!root.current?.contains(document.activeElement)){
    collapsedAt.current=y;automaticCollapse.current=true;setExpanded(false);
   }else if(!compact&&!expanded&&automaticCollapse.current&&y<last.current&&collapsedAt.current-y>80){automaticCollapse.current=false;setExpanded(true);}
   last.current=y;
  }
  window.addEventListener('scroll',scroll,{capture:true,passive:true});
  return()=>window.removeEventListener('scroll',scroll,true);
 },[expanded,compact]);
 function collapse(){automaticCollapse.current=false;setExpanded(false);toggle.current?.focus({preventScroll:true});}
 return <nav ref={root} className={`navigation-capsule ${expanded?'is-expanded':'is-collapsed'}`} aria-label="Navegação principal" onKeyDown={event=>{if(event.key==='Escape'&&expanded){event.preventDefault();collapse();}}}>
  <button ref={toggle} className="navigation-toggle" aria-label={expanded?'Recolher navegação':'Abrir navegação'} aria-expanded={expanded} aria-controls="pari-navigation-items" title={expanded?'Recolher navegação':'Abrir navegação'} onClick={()=>{automaticCollapse.current=false;if(expanded)collapse();else setExpanded(true);}}>
   {expanded?<Navigation size={20} aria-hidden="true"/>:<Menu size={20} aria-hidden="true"/>}
  </button>
  <div id="pari-navigation-items" className="navigation-items" hidden={!expanded}>
   {items.map(({id,label,icon:Icon})=><button key={id} type="button" className="navigation-destination" aria-current={active===id?'page':undefined} onClick={()=>{if(compact)setExpanded(false);onNavigate(id);}}><Icon size={16} aria-hidden="true"/><span>{label}</span></button>)}
  </div>
 </nav>;
}
