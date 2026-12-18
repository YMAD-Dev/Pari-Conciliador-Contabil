# Private customer activity provider

In **Integrações → Empresas e fontes**, import the deployment provider profile, select its OAuth environment file and click **Atualizar atividade**. Importing files does not contact the external service. Only the explicit refresh action requests a token and reads the customer list.

The host stores only the provider profile and an instance-bound Vault reference locally. OAuth secrets are encrypted by the operating system. Tokens remain in host memory. Neither environment file contents nor tokens reach the renderer, Python engine, profile export or public repository. Revoking the Vault reference prevents further requests. Changing provider configuration requires linking credentials again.

Supported contract: OAuth2 client credentials, paginated HTTPS GET customer list, direct fields for source ID, full fiscal document and status. This is an integration contract, not a claim of compatibility with arbitrary APIs.

Example profile with synthetic endpoints:

```json
{
  "version": 1,
  "provider_id": "example.customers",
  "label": "Customer provider",
  "token_url": "https://identity.example.test/token",
  "clients_url": "https://api.example.test/clients",
  "fields": { "id": "customerId", "tax_id": "taxId", "status": "status" },
  "active_value": "active"
}
```

The selected environment file must define `OAUTH_CLIENT_ID`, `OAUTH_CLIENT_SECRET`, `OAUTH_SCOPE`. `AZURE_CLIENT_ID`/`CLIENT_ID`, `AZURE_CLIENT_SECRET`/`CLIENT_SECRET` and `SCOPE` aliases are also accepted. The profile token URL includes any required tenant path. Do not publish an actual deployment profile or environment file.

List parameters are `page` and `pageSize=25`. Responses may be arrays or arrays under `items`, `data`, `results`, `clients`, `value`. Optional total pages may use `totalPages`, `total_pages`, `pageCount`, `page_count` at root or under pagination/meta/data/paging. Inconsistent totals, repeated source IDs, missing pages or more than 500 pages reject the entire snapshot. Redirects are rejected; responses are limited to 1 MiB and requests to 20 seconds, with an overall refresh budget. HTTP 401 allows one token renewal per page. Error responses are never displayed verbatim.

Only exact, unique, checksum-valid fiscal identity matches with the configured active value may become active. Duplicate tax IDs and unknown statuses remain blocked. The trusted engine validates provider binding, directory freshness, timestamps and a maximum 15-minute validity. Refreshing the company directory requires refreshing activity afterward. Activity is not refreshed automatically in the background.

The renderer can request status, native-file selection and refresh using only a connection ID. It cannot supply records, credentials, provider URLs or activity decisions. Internal engine application operations are absent from the preload allowlist.

## Filtro de empresas e Cofre

A lista inicia em **Somente ativas confirmadas**. A busca é aplicada dentro desse filtro; empresas sem confirmação vigente não aparecem. Ao vencer a confirmação, a interface retira a empresa do filtro e bloqueia a consulta. O backend também revalida a elegibilidade antes de ler a fonte. **Todos os cadastros** permite consultar os demais mapas de metadados, mantendo o bloqueio de conteúdo.

O Cofre exibe somente credenciais ativas. Na inicialização, referências revogadas são retiradas do arquivo ativo e arquivadas como metadados locais, sem valor nem ciphertext. O histórico é salvo antes da limpeza; se houver interrupção, a operação pode ser repetida sem perder ou duplicar referências. Credenciais ativas são preservadas.
