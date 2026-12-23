export type Survey={version:number;mode:'sequential'|'parallel';completed:number;total:number;percent:number;complete:boolean;
 sources:{id:string;name:string;kind:string;order:number;complete:boolean;state:string}[];
 phases:{number:number;title:string;state:string;node_id:string|null}[]};
export const phaseOf=(kind:string)=>({inventory:1,patterns:2,normalization:3,engine:4,validation:5,report:6} as Record<string,number>)[kind]??0;
