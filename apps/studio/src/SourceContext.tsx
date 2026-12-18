import { useEffect, useState } from 'react';
import { Button, Dialog, Notice } from './components';
import { request, type PageProps } from './types';

type Company = { external_id: string; name: string; tax_id: string; identity_state: string; eligible: boolean; eligibility: string; valid_until?: string | null };
type Location = { database: string; schema: string; relation: string; module: string; entity: string | null; scope: string; period_columns: string[]; dimensions?: Record<string, { label: string; labels: Record<string, string>; notes: string }> };
type Context = { company: Company; locations: Location[]; total_locations: number; offset: number; next_offset: number | null; schema_fingerprint: string; captured_at: string; collection_allowed: boolean; reason: string };
type Provider = { configured: boolean; credential_active: boolean; provider_label?: string };
type SourceSummary = { status: string; sources: { schema: string; relation: string; entity?: string; status: string; records?: number;
  classifications?: { dimension: string; label: string; status: string; groups: { source_code: string | null; label: string; records: number; mapped: boolean }[] }[];
  link_coverage?: { source_records: number; null_reference_records: number; missing_reference_records: number } }[] };
const ENTITY_LABELS: Record<string, string> = {
  suppliers_in_purchased_services: 'Fornecedores de serviços tomados',
  suppliers_in_incoming_goods: 'Fornecedores de notas de entrada',
};

export default function SourceContext({ instanceId, credentialId, run, busy, error, onClose }: Pick<PageProps, 'run' | 'busy' | 'error'> & { instanceId: string; credentialId: string; onClose: () => void }) {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selected, setSelected] = useState('');
  const [filter, setFilter] = useState('');
  const [companyScope, setCompanyScope] = useState('active');
  const [currentTime, setCurrentTime] = useState(Date.now);
  const [context, setContext] = useState<Context | null>(null);
  const [summary, setSummary] = useState<SourceSummary | null>(null);
  const [localError, setLocalError] = useState('');
  const [provider, setProvider] = useState<Provider>({ configured: false, credential_active: false });
  const [activityResult, setActivityResult] = useState<{ active: number; source_records: number; valid_until: string } | null>(null);
  const isActive = (company: Company) => company.eligible && Boolean(company.valid_until) && Date.parse(company.valid_until!) > currentTime;
  const activeCompanies = companies.filter(isActive);
  const visibleCompanies = (companyScope === 'active' ? activeCompanies : companies).filter(company => `${company.external_id} ${company.name} ${company.tax_id}`.toLocaleLowerCase().includes(filter.toLocaleLowerCase()));
  const clearSelection = () => { setSelected(''); setContext(null); setSummary(null); };
  useEffect(() => {
    const timer = window.setInterval(() => setCurrentTime(Date.now()), 15000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (companyScope === 'active' && selected && !activeCompanies.some(company => company.external_id === selected)) clearSelection();
  }, [companies, currentTime, companyScope, selected]);
  const reloadActivity = async () => {
    try {
      setProvider(await request<Provider>('source.provider.status', { id: instanceId }));
      const result = await request<{ companies: Company[] }>('source.companies', { id: instanceId });
      setCompanies(result.companies); setContext(null); setSelected(''); setSummary(null); setLocalError('');
    } catch { setLocalError('Não foi possível atualizar a atividade no diretório local.'); }
  };
  useEffect(() => {
    let mounted = true;
    void request<{ companies: Company[] }>('source.companies', { id: instanceId }).then(result => { if (mounted) setCompanies(result.companies); }).catch(() => { if (mounted) setLocalError('Não foi possível consultar o diretório local.'); });
    void request<Provider>('source.provider.status', { id: instanceId }).then(result => { if (mounted) setProvider(result); }).catch(() => { if (mounted) setLocalError('Não foi possível consultar a configuração do provedor de atividade.'); });
    return () => { mounted = false; };
  }, [instanceId]);
  const loadContext = async (companyCode: string, offset = 0) => {
    const result = await run<Context>('source.context', { id: instanceId, company_code: companyCode, offset });
    if (result) setContext(result);
  };
  return <Dialog title="Empresas e fontes Alterdata" wide busy={busy} error={error || localError} onClose={onClose}>
    <Notice>O cadastro vem do Alterdata. A atividade deve ser confirmada pelo provedor de elegibilidade. Nome parecido, existência de lançamentos ou status do Alterdata não liberam uma empresa.</Notice>
    <fieldset><legend>Atividade das empresas{provider.provider_label ? ` · ${provider.provider_label}` : ''}</legend>
      <p>{provider.configured
        ? provider.credential_active ? 'Credencial vinculada ao Cofre. Atualize a atividade para confirmar quais empresas podem ser consultadas.' : 'Vincule o arquivo de credenciais da API para consultar a atividade.'
        : 'Importe o perfil de conexão fornecido para esta implantação e depois vincule o arquivo de credenciais da API.'}</p>
      <div className="connector-toolbar">
        <Button variant="quiet" disabled={busy} onClick={async () => { if (await run('source.provider.configure-file', { id: instanceId })) await reloadActivity(); }}>{provider.configured ? 'Trocar perfil do provedor' : 'Importar perfil do provedor'}</Button>
        <Button variant="secondary" disabled={busy || !provider.configured} onClick={async () => { if (await run('source.provider.credentials-file', { id: instanceId })) await reloadActivity(); }}>Vincular credenciais da API</Button>
        <Button disabled={busy || !provider.credential_active} onClick={async () => {
          const result = await run<{ active: number; source_records: number; valid_until: string }>('source.provider.refresh', { id: instanceId });
          if (result) { setActivityResult(result); await reloadActivity(); }
        }}>Atualizar atividade</Button>
      </div>
      {activityResult && <p role="status">{Date.parse(activityResult.valid_until) > currentTime
        ? `${activityResult.active} empresas confirmadas ativas entre ${activityResult.source_records} cadastros do provedor. Confirmação válida até ${new Date(activityResult.valid_until).toLocaleTimeString('pt-BR')}.`
        : 'A confirmação de atividade venceu. Atualize a atividade para consultar as empresas.'}</p>}
      <small>O arquivo de credenciais é lido pelo aplicativo e protegido no Cofre. A consulta externa acontece ao clicar em Atualizar atividade.</small>
    </fieldset>
    <div className="connector-toolbar"><Button variant="secondary" disabled={busy || !credentialId} onClick={async () => {
      if (await run('source.directory', { id: instanceId, credential_id: credentialId }, 'Diretório atualizado.')) {
        const result = await request<{ companies: Company[] }>('source.companies', { id: instanceId });
        setCompanies(result.companies); setContext(null); setSelected('');
      }
    }}>Atualizar empresas</Button><Button variant="quiet" disabled={busy} onClick={async () => { await run('source.profile.import-file', { id: instanceId }, 'Perfil de leitura importado.'); }}>Importar perfil de leitura</Button></div>
    <label className="field">Exibir empresas<select value={companyScope} disabled={busy} onChange={event => { setCompanyScope(event.target.value); clearSelection(); }}><option value="active">Somente ativas confirmadas ({activeCompanies.length})</option><option value="all">Todos os cadastros ({companies.length})</option></select></label>
    <label className="field">Buscar empresa<input value={filter} onChange={event => { setFilter(event.target.value); clearSelection(); }} placeholder="Nome, código ou documento" /></label>
    <p>{activeCompanies.length} empresas com atividade vigente · {companies.length} cadastros no Alterdata.</p>
    {!visibleCompanies.length && <Notice>{filter ? 'Nenhuma empresa corresponde à busca neste filtro.' : companyScope === 'active' ? 'Nenhuma empresa com atividade confirmada no momento. Atualize a atividade ou selecione Todos os cadastros para consultar os demais mapas.' : 'Atualize as empresas para carregar o diretório do Alterdata.'}</Notice>}
    <label className="field">Empresa do Alterdata<select value={selected} disabled={busy || !visibleCompanies.length} onChange={event => { const code = event.target.value; setSelected(code); setContext(null); setSummary(null); if (code) void loadContext(code); }}><option value="">{visibleCompanies.length ? `Selecione entre ${visibleCompanies.length} ${companyScope === 'active' ? 'empresas ativas' : 'cadastros'}` : 'Nenhuma empresa disponível neste filtro'}</option>{visibleCompanies.map(company => <option value={company.external_id} key={company.external_id}>{company.external_id} · {company.name}{company.identity_state === 'ambiguous' ? ' · Identidade ambígua' : ''}</option>)}</select></label>
    {context && <>
      <p><strong>{context.company.name}</strong><br />Código {context.company.external_id} · Documento {context.company.tax_id || 'não informado'}</p>
      <Notice>{isActive(context.company)
        ? 'Atividade confirmada pelo provedor. A consulta de contagens e períodos está disponível para fontes com escopo revisado; a elegibilidade será conferida novamente antes da leitura.'
        : `${context.company.identity_state === 'ambiguous' ? 'Identidade fiscal ambígua: existem cadastros com o mesmo documento. ' : ''}Elegibilidade pendente. Este mapa mostra metadados; a leitura de conteúdo ainda está bloqueada.`}</Notice>
      <Button disabled={busy || !isActive(context.company) || !credentialId} onClick={async () => { const result = await run<SourceSummary>('source.summary', { id: instanceId, credential_id: credentialId, company_code: selected }); if (result) setSummary(result); }}>Consultar contagens e periodos</Button>
      {summary && <section aria-label="Resumo das fontes consultadas">
        <Notice>Resumo das fontes da empresa. Contagens e classificações ajudam a localizar informações; a conciliação contábil exige a análise dos valores e documentos.</Notice>
        <p>{summary.sources.length} fontes consultadas. {summary.sources.filter(source => source.status !== 'PASS').length} com lacunas ou falhas para revisar.</p>
        <div className="table-scroll"><table><thead><tr><th>Fonte</th><th>Registros</th><th>Resultado</th></tr></thead><tbody>{summary.sources.map(source => <tr key={`${source.schema}.${source.relation}.${source.entity || ''}`}>
          <td>{ENTITY_LABELS[source.entity || ''] || source.entity || 'Fonte consultada'}<br /><small>{source.schema}.{source.relation}</small></td><td>{source.records?.toLocaleString('pt-BR') ?? 'Indisponível'}</td>
          <td><strong>{source.status === 'PASS' ? 'Consultada' : source.status === 'PARTIAL' ? 'Revisar lacunas' : 'Falha na consulta'}</strong>
            {(source.classifications || []).map(classification => <div key={classification.dimension}><p>{classification.label}</p>
              {classification.groups.length ? <ul>{classification.groups.map((group, index) => <li key={index}>{group.mapped ? group.label : `Código ${group.source_code ?? 'ausente'} sem classificação confirmada`}: {group.records.toLocaleString('pt-BR')}</li>)}</ul> : <p>{classification.status === 'EMPTY' ? 'Sem registros nesta fonte.' : 'Classificação indisponível; consulte os detalhes técnicos.'}</p>}
            </div>)}
            {source.link_coverage && (source.link_coverage.missing_reference_records > 0 || source.link_coverage.null_reference_records > 0) && <p>Referências sem cadastro: {source.link_coverage.missing_reference_records}. Sem identificador: {source.link_coverage.null_reference_records}.</p>}
          </td></tr>)}</tbody></table></div>
        <details><summary>Detalhes técnicos do resumo</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 11 }}>{JSON.stringify(summary, null, 2)}</pre></details>
      </section>}
      <p>{context.total_locations} locais identificados como fontes ou candidatos. Objetos candidatos ainda precisam de validação de escopo e significado.</p>
      <div className="table-scroll"><table><thead><tr><th>Fonte</th><th>Módulo</th><th>Escopo</th><th>Campos de data</th></tr></thead><tbody>{context.locations.map(location => <tr key={`${location.database}.${location.schema}.${location.relation}.${location.entity || ''}`}><td>{location.schema}.{location.relation}<br /><small>{location.entity || 'Significado pendente'}</small>{Object.entries(location.dimensions || {}).map(([name, definition]) => <details key={name}><summary>{definition.label}</summary><p>{Object.entries(definition.labels).map(([code, label]) => `${code}: ${label}`).join(' | ')}</p><small>{definition.notes}</small></details>)}</td><td>{location.module}</td><td>{location.scope === 'candidate_only' ? 'Candidato' : 'Regra revisada'}</td><td>{location.period_columns.join(', ') || 'Não identificado'}</td></tr>)}</tbody></table></div>
      <div className="form-actions"><Button variant="quiet" disabled={busy || context.offset === 0} onClick={() => { void loadContext(selected, Math.max(0, context.offset - 200)); }}>Anterior</Button><span>{Math.min(context.offset + 1, context.total_locations)}–{Math.min(context.offset + 200, context.total_locations)} de {context.total_locations}</span><Button variant="quiet" disabled={busy || context.next_offset === null} onClick={() => { if (context.next_offset !== null) void loadContext(selected, context.next_offset); }}>Próximas fontes</Button></div>
    </>}
  </Dialog>;
}
