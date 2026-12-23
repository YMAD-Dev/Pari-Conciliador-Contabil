export type Survey={version:number;mode:'sequential'|'parallel';completed:number;total:number;percent:number;complete:boolean;
 sources:{id:string;name:string;kind:string;order:number;complete:boolean;state:string}[];
 phases:{number:number;title:string;state:string;node_id:string|null}[]};
export const phaseOf=(kind:string)=>({inventory:1,patterns:2,normalization:3,engine:4,validation:5,report:6} as Record<string,number>)[kind]??0;
const captions=['Fontes','Inventário','Padrões','Extratos','Classificação','Liberação','Entrega'];
export default function SurveyPhases({value,selected,onSelect}:{value:Survey;selected:number;onSelect:(phase:number)=>void}){
 return <nav className="survey-phases" aria-label="Fases da conciliação">{value.phases.map(p=><button key={p.number} aria-label={`Fase ${p.number} — ${p.title}`} title={p.title} aria-current={selected===p.number?'step':undefined} onClick={()=>onSelect(p.number)}><span>{p.number}</span><strong>{captions[p.number]||p.title}</strong><small>{p.number===0?`${value.completed}/${value.total} fontes`:p.state==='succeeded'?'Concluída':p.state==='running'?'Em execução':p.state==='needs_attention'?'Revisão':p.state==='blocked'?'Erro':'Aguardando'}</small></button>)}</nav>;
}
