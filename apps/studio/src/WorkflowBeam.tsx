import {BaseEdge,getSmoothStepPath,type EdgeProps} from '@xyflow/react';

// Rounded step connections inspired by the supplied Animated Beam reference.
// Animation is driven by actual execution state; CSS handles reduced motion.
export default function WorkflowBeam(props:EdgeProps){
 const [path]=getSmoothStepPath({...props,borderRadius:18});
 const active=props.data?.active===true;
 return <>
  <BaseEdge id={props.id} path={path} markerEnd={props.markerEnd}/>
  {active&&<path className="workflow-beam-pulse" d={path} fill="none" pathLength={1} aria-hidden="true"/>}
 </>;
}
