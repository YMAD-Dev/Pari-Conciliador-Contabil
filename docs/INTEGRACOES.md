> Update: Nibo Contador in the Studio catalog now uses the official MCP endpoint and OAuth PKCE. See [NIBO_MCP.md](NIBO_MCP.md). The financial REST adapter described below is legacy and is not the Contador integration.

# Sprint 02 integrations

This page distinguishes local implementation from provider and deployment homologation. Synthetic tests prove local adapter behavior only.

## Alterdata PostgreSQL discovery

O Studio solicita servidor/IP, usuário e senha, protegendo a senha no Cofre do sistema. Banco, porta, modo TLS e certificado CA ficam nas opções avançadas. O inventário usa uma transação somente leitura e registra schemas, tabelas, views, colunas, chaves, índices e comentários acessíveis, com histórico privado. A etapa de catálogo consulta metadados; diretório e resumos de conteúdo são operações separadas.

The scanner retains unknown relations and uses generic module-name heuristics only as candidates. Studio supports a reviewed private company directory, exact fiscal identity matching and explicit customer-activity refresh from an authorized private OAuth provider. Reviewed suffix, company-column and single-hop linked rules enable aggregate coverage queries for eligible companies. This does not normalize account balances, entries, invoices, payroll, vacations, 13th salary, suppliers or taxes into canonical business records.

Perfis revisados também podem declarar classificações por código ou sinal, com hashes das evidências. O resumo mostra códigos sem significado confirmado e referências sem correspondência como lacunas; não usa categorias padrão para ocultá-los. A convenção de sinais pertence à implantação e não é fixada no core. Veja [regras e limites do contexto](SOURCE_CONTEXT.md).

The public Alterdata ePlugin documentation describes outbound accounting entry import, not the read-only PostgreSQL schema or its semantics. This connector must not be represented as a complete Alterdata integration until an authorized installation has validated schema access and the mappings. Deployment schemas, source inventories and live validation data remain private and are not part of the public repository.

## Company directory and eligibility

The public SDK defines `CompanyDirectoryProvider`, `CustomerEligibilityProvider` and validation of eligibility responses by fiscal identity. The core does not assume a vendor, infer status, or treat responses without origin as valid. A deployment must configure and authorize its own provider. Studio includes a generic client-credentials/paginated-customer contract with private native-file configuration, encrypted Vault credentials and explicit refresh. See [provider setup and limits](ELIGIBILITY_PROVIDER.md).

Missing, ambiguous, unknown or stale eligibility must never mark a company as active. Metadata candidates may be inspected while activity is unconfirmed; content queries remain blocked until the provider returns a valid current match and the source scope is reviewed.

## Nibo finance

`pari_sdk.adapters.nibo.NiboFinancialConnector` normalizes financial schedules from documented `GET /empresas/v1/schedules`. The Studio host transport fixes the origin and route, resolves a Vault credential scoped to the connector instance, uses the `ApiToken` header, rejects redirects, limits response size and sanitizes failures. The adapter requires `financial.read`, a single configured Pari company, pagination up to 500 items and due-date ordering.

The adapter and transport have synthetic tests only. No Nibo token or real API was used. The connector does not replace bank statements, settlement events, partial-payment behavior or reconciliation items. Confirm the account/company scope and financial semantics against an authorized Nibo account before production use. Official references: [API schedules](https://nibo.readme.io/reference/listar-todos-agendamentos), [query guide](https://ajuda.nibo.com.br/pt-BR/articles/8684752-consultas-utilizando-a-api-do-nibo).

## Sprint 02 completion gate

Sprint 02 remains in progress until all of these are evidenced:

- an explicitly authorized eligibility provider supplies complete, fresh, unique company identities and active status.
- An authorized Alterdata PostgreSQL installation validates catalog visibility, company isolation and mappings for required modules and periods.
- A conta Nibo autorizada valida OAuth, descoberta MCP e as operações de leitura efetivamente implementadas. A existência de uma ferramenta anunciada não comprova suporte a essa operação; o adaptador financeiro REST legado tem validação separada.
- Failure, revocation, timeout, partial response and secret-handling checks pass in the packaged application.

Local synthetic tests and a successful build do not satisfy the real-source gate.


## Simplified desktop setup

Alterdata setup asks for a server/IP, PostgreSQL user and password. The password is stored in the OS Vault during setup. Advanced options expose the port (5432 by default), an optional database and TLS settings. With no database specified, discovery connects to postgres (or template1 as fallback) to enumerate connectable databases and saves a separate inventory for each. A failed database is reported separately; a partial discovery is not complete coverage. Database names participate in inventory fingerprints.

TLS defaults to require (encrypted, without certificate identity verification). Administrators can select verify-ca or verify-full. An explicit prefer compatibility option may use an unencrypted connection if the server has no TLS; use it only on a trusted network. No TLS downgrade is automatic. A PostgreSQL role must still permit login and SELECT. An application login is not guaranteed to be a PostgreSQL login.


## Connection and discovery stages

1. Read credentials from the OS Vault through the trusted desktop host. Never put secrets in command arguments, logs or profiles.
2. Connect with the selected TLS mode and fixed read-only session settings, connection/statement/lock timeouts. Preserve username/password case.
3. Confirm transaction_read_only=on before discovery.
4. Connect to the explicitly configured database, or enumerate databases through postgres (template1 fallback) using CONNECT privileges.
5. Catalog only relations for which both schema USAGE and relation SELECT are available. Preserve unknown relations.
6. Save a separate private snapshot per database, its fingerprint and the discovery summary. Report failures as partial coverage.

Catalog limits currently allow 50,000 relations and 1,000,000 columns per database. An authenticated connection that exceeds these bounds must report a discovery limit, not an invalid-login or network error. Discovery counts do not prove semantic mapping of modules, company eligibility or correctness of accounting records.
