import {useEffect,useState} from 'react';
import {BaseEdge,getSmoothStepPath,type EdgeProps} from '@xyflow/react';

// Rounded step connections inspired by the supplied Animated Beam reference.
// Animation is driven by actual execution state; CSS handles reduced motion.
export default function WorkflowBeam(props:EdgeProps){
 const [reduced,setReduced]=useState(()=>window.matchMedia('(prefers-reduced-motion: reduce)').matches);
 useEffect(()=>{const query=window.matchMedia('(prefers-reduced-motion: reduce)');const update=()=>setReduced(query.matches);query.addEventListener('change',update);return()=>query.removeEventListener('change',update);},[]);
 const [path]=getSmoothStepPath({...props,borderRadius:18});
 const active=props.data?.active===true;
 return <>
  <BaseEdge id={props.id} path={path} markerEnd={props.markerEnd}/>
  {active&&!reduced&&<g className="workflow-beam-pulse" aria-hidden="true">{[0,1,2].map(i=><circle key={i} className="workflow-beam-dot" r={i===0?3:2} opacity={1-i*.22}>
   <animateMotion dur="2.4s" repeatCount="indefinite" begin={`${-i*.8}s`} path={path}/>
   <animate attributeName="r" values="2;3.5;2" dur="1.2s" begin={`${-i*.4}s`} repeatCount="indefinite"/>
  </circle>)}</g>}
 </>;
}
