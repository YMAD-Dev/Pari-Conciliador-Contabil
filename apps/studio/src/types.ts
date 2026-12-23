export interface Manifest {
  id: string; name: string; version: string; category: string; author: string; license: string;
  capabilities: string[]; required_permissions: string[]; distribution: 'public' | 'private';
}
export interface ConnectorInstance {
  id: string; connector_id: string; label: string; manifest: Manifest; enabled: boolean;
  sample_size: number; configuration: Record<string, unknown>; state: string; last_tested: string | null; last_result: string | null;
}
export interface Transaction { id: string; date: string; description: string; amount_minor: number; kind: string }
export interface Reconciliation { id: string; company: string; initials: string; period: string; records: number; state: string; label: string }
export interface Credential { id: string; label: string; instance_id: string; created_at: string; revoked: boolean; purpose?: string }
export interface Snapshot {
  preferences: { workspace_name: string; default_year: number; onboarding_complete: boolean; demo_loaded: boolean; revision: number };
  catalog: Manifest[]; instances: ConnectorInstance[]; credentials: Credential[]; audit_count: number;
  dashboard: { synthetic: boolean; companies: { id: string; name: string; initials: string }[]; transactions: Transaction[];
    reconciliations: Reconciliation[]; opening_minor: number | null; closing_minor: number | null };
  native: { version: string; vault_available: boolean; platform: string; storage: string; packaged: boolean };
}
export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: string };
export type Run = <T = Record<string, unknown>>(operation: string, payload?: Record<string, unknown>, message?: string) => Promise<T | null>;
export interface PageProps { snapshot: Snapshot; run: Run; busy: boolean; error: string }
declare global { interface Window { pari?: { invoke<T>(operation: string, payload?: Record<string, unknown>): Promise<ApiResult<T>>; watchAssistant?(id:string,callback:(value:AssistantActivityEvent)=>void):()=>void } } }
export type AssistantActivityEvent={session_id:string;sequence:number;activity:{id:string;state:string;revision:number;nodes:{label:string;state:string}[];events:{sequence:number;state:string}[]}};

export async function request<T>(operation: string, payload: Record<string, unknown> = {}): Promise<T> {
  if (!window.pari) throw new Error('Abra o Pari pelo aplicativo desktop para usar a configuração e o cofre local.');
  const response = await window.pari.invoke<T>(operation, payload);
  if (!response.ok) throw new Error(response.error);
  return response.data;
}

export const money = (minor: number) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(minor / 100);
export const dateLabel = (value: string) => new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value));
export const capabilityLabel = (capability: string) => ({ 'nibo.mcp.tools': 'Ferramentas MCP', 'nibo.clients.read': 'Clientes do escritorio', 'companies.read': 'Empresas sintéticas', 'accounting.read': 'Registros contábeis sintéticos', 'documents.browse': 'Documentos virtuais', 'financial.titles.read': 'Agendamentos financeiros' }[capability] || capability);
