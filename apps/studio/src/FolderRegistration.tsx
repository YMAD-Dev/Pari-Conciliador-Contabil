import {useState} from 'react';
import {FolderPlus} from 'lucide-react';
import {Button,Dialog,Notice} from './components';
import type {Run} from './types';
const PROVIDERS:Record<string,string>={filesystem:'Pasta local',smb:'Pasta de rede','google-drive-desktop':'Google Drive para computador','onedrive-desktop':'OneDrive neste computador','sharepoint-desktop':'SharePoint sincronizado'};
export default function FolderRegistration({run,busy,onSaved}:{run:Run;busy:boolean;onSaved?:()=>void|Promise<void>}){
 const [addOpen,setAddOpen]=useState(false);const [label,setLabel]=useState('Documentos da contabilidade');const [provider,setProvider]=useState('filesystem');const [accessMode,setAccessMode]=useState('input');
 return <><Button onClick={()=>setAddOpen(true)} disabled={busy}><FolderPlus size={17}/>Adicionar pasta</Button>
    {addOpen && <Dialog title="Adicionar pasta de documentos" onClose={() => setAddOpen(false)} busy={busy}><p>Escolha uma pasta local, de rede ou disponível pelo aplicativo de sincronização. O Pari usará o acesso que seu usuário já possui.</p><label htmlFor="repository-label">Nome da pasta no Pari</label><input id="repository-label" value={label} maxLength={80} onChange={event => setLabel(event.target.value)} />
      <label>Tipo de armazenamento<select value={provider} onChange={e=>setProvider(e.target.value)} disabled={busy}>{Object.entries(PROVIDERS).map(([value,name])=><option key={value} value={value}>{name}</option>)}</select></label>
      <label>Uso da pasta<select value={accessMode} onChange={e=>setAccessMode(e.target.value)} disabled={busy}><option value="input">Entrada: consultar documentos</option><option value="output">Saída: entregar pacotes revisados</option><option value="both">Entrada e saída</option></select></label>
      {provider.endsWith('-desktop') && <Notice>A pasta precisa estar acessível pelo aplicativo de sincronização. O recibo local não confirma a sincronização na nuvem.</Notice>}
      {accessMode!=='input' && <Notice kind="warning">Esta pasta poderá receber novas pastas de pacotes quando você iniciar uma entrega. Arquivos existentes não serão substituídos.</Notice>}
      <div className="form-actions"><Button variant="quiet" disabled={busy} onClick={() => setAddOpen(false)}>Cancelar</Button><Button disabled={busy || !label.trim()} onClick={async () => { const result = await run<{ id?: string; canceled?: boolean }>('repository.select-folder', { label,provider,access_mode:accessMode }); if (result?.id) { setAddOpen(false); await onSaved?.(); } }}>Escolher pasta no computador</Button></div></Dialog>}
 </>;
}
