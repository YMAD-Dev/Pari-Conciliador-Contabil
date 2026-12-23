import {Database} from 'lucide-react';
const assets=import.meta.glob('./assets/integrations/*.webp',{eager:true,query:'?url',import:'default'}) as Record<string,string>;
export default function IntegrationLogo({name,kind='',size=36}:{name:string;kind?:string;size?:number}){
 const n=name.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const key=/alterdata/.test(n)?'alterdata':/nibo/.test(n)?'nibo':/google|drive-desktop/.test(n)?'google_drive':/sharepoint/.test(n)?'sharepoint':/onedrive|one drive/.test(n)?'one_drive':/lumen/.test(n)?'lumen_braia':/conta.azul/.test(n)?'conta_azul':/postgres/.test(n)?'postgresql':/sefaz|fiscal/.test(n)||kind==='fiscal'?'sefaz':/rede|pasta|arquivo/.test(n)||kind==='repository'?'rede_pastas':null;
 const url=key&&assets[`./assets/integrations/${key}.webp`];
 return url?<img className="integration-logo" src={url} alt="" width={size} height={size} style={{width:size,height:size}}/>:<Database size={size} aria-hidden="true"/>;
}
