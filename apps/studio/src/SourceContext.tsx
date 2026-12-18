import { useEffect, useState } from 'react';
import { Button, Dialog, Notice } from './components';
import { request, type PageProps } from './types';

type Company = { external_id: string; name: string; tax_id: string; identity_state: string; eligible: boolean; eligibility: string };
type Location = { database: string; schema: string; relation: string; module: string; entity: string | null; scope: string; period_columns: string[] };
type Context = { company: Company; locations: Location[]; total_locations: number; offset: number; next_offset: number | null; schema_fingerprint: string; captured_at: string; collection_allowed: boolean; reason: string };

export default function SourceContext({ instanceId, credentialId, run, busy, error, onClose }: Pick<PageProps, 'run' | 'busy' | 'error'> & { instanceId: string; credentialId: string; onClose: () => void }) {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selected, setSelected] = useState('');
  const [filter, setFilter] = useState('');
  const [context, setContext] = useState<Context | null>(null);
  const [summary, setSummary] = useState<Record<string, unknown> | null>(null);
  const [localError, setLocalError] = useState('');
  useEffect(() => {
    let mounted = true;
    void request<{ companies: Company[] }>('source.companies', { id: instanceId }).then(result => { if (mounted) setCompanies(result.companies); }).catch(() => { if (mounted) setLocalError('Não foi possível consultar o diretório local.'); });
    return () => { mounted = false; };
  }, [instanceId]);
  const loadContext = async (companyCode: string, offset = 0) => {
    const result = await run<Context>('source.context', { id: instanceId, company_code: companyCode, offset });
    if (result) setContext(result);
  };
  return <Dialog title="Empresas e fontes Alterdata" wide busy={busy} error={error || localError} onClose={onClose}>
    <Notice>O cadastro vem do Alterdata. A atividade deve ser confirmada pelo provedor de elegibilidade. Nome parecido, existência de lançamentos ou status do Alterdata não liberam uma empresa.</Notice>
    <div className="connector-toolbar"><Button variant="secondary" disabled={busy || !credentialId} onClick={async () => {
      if (await run('source.directory', { id: instanceId, credential_id: credentialId }, 'Diretório atualizado.')) {
        const result = await request<{ companies: Company[] }>('source.companies', { id: instanceId });
        setCompanies(result.companies); setContext(null); setSelected('');
      }
    }}>Atualizar empresas</Button><Button variant="quiet" disabled={busy} onClick={async () => { await run('source.profile.import-file', { id: instanceId }, 'Perfil de leitura importado.'); }}>Importar perfil de leitura</Button></div>
    <label className="field">Buscar empresa<input value={filter} onChange={event => setFilter(event.target.value)} placeholder="Nome, código ou documento" /></label>
    <label className="field">Empresa do Alterdata<select value={selected} disabled={busy} onChange={event => { const code = event.target.value; setSelected(code); setContext(null); setSummary(null); if (code) void loadContext(code); }}><option value="">Selecione entre {companies.length} cadastros</option>{companies.filter(company => `${company.external_id} ${company.name} ${company.tax_id}`.toLocaleLowerCase().includes(filter.toLocaleLowerCase())).map(company => <option value={company.external_id} key={company.external_id}>{company.external_id} · {company.name}{company.identity_state === 'ambiguous' ? ' · Identidade ambígua' : ''}</option>)}</select></label>
    {context && <>
      <p><strong>{context.company.name}</strong><br />Código {context.company.external_id} · Documento {context.company.tax_id || 'não informado'}</p>
      <Notice>{context.company.eligible
        ? 'Atividade confirmada pelo provedor. A consulta de contagens e períodos está disponível para fontes com escopo revisado; a elegibilidade será conferida novamente antes da leitura.'
        : `${context.company.identity_state === 'ambiguous' ? 'Identidade fiscal ambígua: existem cadastros com o mesmo documento. ' : ''}Elegibilidade pendente. Este mapa mostra metadados; a leitura de conteúdo ainda está bloqueada.`}</Notice>
      <Button disabled={busy || !context.company.eligible || !credentialId} onClick={async () => { const result = await run('source.summary', { id: instanceId, credential_id: credentialId, company_code: selected }); if (result) setSummary(result); }}>Consultar contagens e periodos</Button>
      {summary && <><Notice>Resumo agregado das fontes com escopo revisado. Nao constitui balancete nem conciliacao.</Notice><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 11 }}>{JSON.stringify(summary, null, 2)}</pre></>}
      <p>{context.total_locations} locais identificados como fontes ou candidatos. Objetos candidatos ainda precisam de validação de escopo e significado.</p>
      <div className="table-scroll"><table><thead><tr><th>Fonte</th><th>Módulo</th><th>Escopo</th><th>Campos de data</th></tr></thead><tbody>{context.locations.map(location => <tr key={`${location.database}.${location.schema}.${location.relation}`}><td>{location.schema}.{location.relation}<br /><small>{location.entity || 'Significado pendente'}</small></td><td>{location.module}</td><td>{location.scope === 'candidate_only' ? 'Candidato' : 'Regra revisada'}</td><td>{location.period_columns.join(', ') || 'Não identificado'}</td></tr>)}</tbody></table></div>
      <div className="form-actions"><Button variant="quiet" disabled={busy || context.offset === 0} onClick={() => { void loadContext(selected, Math.max(0, context.offset - 200)); }}>Anterior</Button><span>{Math.min(context.offset + 1, context.total_locations)}–{Math.min(context.offset + 200, context.total_locations)} de {context.total_locations}</span><Button variant="quiet" disabled={busy || context.next_offset === null} onClick={() => { if (context.next_offset !== null) void loadContext(selected, context.next_offset); }}>Próximas fontes</Button></div>
    </>}
  </Dialog>;
}
