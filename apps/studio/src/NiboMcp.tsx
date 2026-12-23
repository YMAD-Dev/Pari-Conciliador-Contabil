import IntegrationLogo from './IntegrationLogo';
import { useEffect, useState } from 'react';
import { Form, Button, Busy, Dialog, Notice } from './components';
import { request, type ConnectorInstance, type PageProps } from './types';

const endpoint = 'https://mcp-contador.nibo.com.br/mcp';
type Status = { status: string; message: string; tools: { name: string; description: string }[] };

export function NiboMcpSetup({ snapshot, run, busy, error, onClose }: PageProps & { onClose: () => void }) {
  const [label, setLabel] = useState('Nibo Contador');
  const [createdId, setCreatedId] = useState('');
  return <Dialog title="Conectar ao Nibo Contador" busy={busy} error={error} onClose={onClose}>
    <p>Entre na sua conta Nibo no navegador e autorize o acesso do Pari ao seu escritório.</p>
    <Form onSubmit={async event => {
      event.preventDefault();
      let id = createdId;
      if (!id) {
        const previous = new Set(snapshot.instances.map(item => item.id));
        const result = await run<{ instances: ConnectorInstance[] }>('connector.install', {
          connector_id: 'nibo.contador.mcp', label, sample_size: 1,
        });
        if (!result) return;
        id = result.instances.find(item => !previous.has(item.id) && item.connector_id === 'nibo.contador.mcp')?.id || '';
        if (!id) return;
        setCreatedId(id);
      }
      if (await run('nibo.mcp.connect', { id })) onClose();
    }}>
      <label className="field">Nome da conexão<input value={label} onChange={event => setLabel(event.target.value)} required maxLength={80} /></label>
      <label className="field">Endereço MCP oficial<input value={endpoint} readOnly /></label>
      <Notice>O login acontece no Nibo. O Pari protege a autorização no Cofre deste computador. Você não precisa informar token nem identificador de empresa.</Notice>
      <div className="form-actions"><Button variant="secondary" onClick={onClose} disabled={busy}>Cancelar</Button><Button type="submit" disabled={busy}>{busy ? <Busy /> : 'Conectar minha conta Nibo'}</Button></div>
    </Form>
  </Dialog>;
}

export function NiboMcpCard({ instance, run, busy, onRemove }: Pick<PageProps, 'run' | 'busy'> & { instance: ConnectorInstance; onRemove: () => void }) {
  const [status, setStatus] = useState<Status>({ status: 'disconnected', message: 'Conecte sua conta para autorizar o Pari.', tools: [] });
  const [clients, setClients] = useState('');
  const [details, setDetails] = useState(false);
  useEffect(() => {
    let mounted = true;
    const refresh = async () => {
      if (!instance.enabled) return;
      try { const result = await request<Status>('nibo.mcp.status', { id: instance.id }); if (mounted) setStatus(result); }
      catch { if (mounted) setStatus(previous => ({ ...previous, status: 'error', message: 'Não foi possível consultar a conexão. Tente novamente.' })); }
    };
    void refresh();
    const timer = setInterval(() => { void refresh(); }, 2000);
    return () => { mounted = false; clearInterval(timer); };
  }, [instance.id, instance.enabled]);
  const waiting = ['connecting', 'waiting'].includes(status.status);
  const connected = status.status === 'connected';
  return <article className="panel connector-instance">
    <div className="connector-identity"><div><h2><IntegrationLogo name="nibo"/> {instance.label}</h2><p>Nibo Contador · MCP oficial</p></div><span className={`status ${connected ? 'success' : 'neutral'}`}>{connected ? 'Conectado' : waiting ? 'Aguardando autorização' : 'Desconectado'}</span></div>
    <p className="connector-result" role="status">{status.message}</p>
    <div className="connector-toolbar">
      {!connected && <Button disabled={busy || waiting || !instance.enabled} onClick={async () => { const result = await run<Status>('nibo.mcp.connect', { id: instance.id }); if (result) setStatus(result); }}>{waiting ? <Busy /> : 'Conectar minha conta Nibo'}</Button>}
      {connected && <Button disabled={busy} onClick={async () => {
        const result = await run<{ content: { type: string; text?: string }[] }>('nibo.mcp.clients', { id: instance.id });
        if (result) setClients(result.content.filter(item => item.type === 'text').map(item => item.text || '').join('\n'));
      }}>Consultar clientes</Button>}
      <Button variant="quiet" disabled={busy} onClick={() => setDetails(value => !value)}>Detalhes da conexão</Button>
      {(connected || waiting) && <Button variant="quiet" disabled={busy} onClick={async () => { const result = await run<Status>('nibo.mcp.disconnect', { id: instance.id }); if (result) { setStatus(result); setClients(''); } }}>Desconectar neste computador</Button>}
      <Button variant="quiet" disabled={busy || waiting} onClick={onRemove}>Remover conexão</Button>
    </div>
    {details && <Dialog drawer title="Detalhes da conexão Nibo" onClose={()=>setDetails(false)}><IntegrationLogo name="nibo" size={52}/><p>{endpoint}</p><p>A autorização é exclusiva deste Pari. Desconectar remove os tokens locais; gerencie também os acessos autorizados na sua conta Nibo.</p><p>{status.tools.length} ferramentas anunciadas pelo Nibo. Nesta versão, o Pari permite somente consultar clientes.</p><ul>{status.tools.map(tool => <li key={tool.name}>{tool.name}</li>)}</ul></Dialog>}
    {clients && <Dialog title="Clientes retornados pelo Nibo" onClose={() => setClients('')}><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 12 }}>{clients}</pre></Dialog>}
  </article>;
}
