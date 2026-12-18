# Sprint 02 integrations

This page distinguishes local implementation from provider and deployment homologation. Synthetic tests prove local adapter behavior only.

## Alterdata PostgreSQL discovery

The Studio now accepts a PostgreSQL host, database, user, verified TLS mode and optional CA certificate path. The password is entered separately in the operating-system Vault. Discovery uses a read-only transaction, enumerates readable schemas, tables, views, materialized views, columns, primary/foreign keys, indexes and comments, and stores a versioned inventory in the local Pari database. It never selects source rows.

The scanner retains unknown relations and uses generic module-name heuristics only as candidates. Company coverage mapping exists in the SDK and accepts only active companies with verified tax identities, but Studio does not yet obtain those companies from an authorized eligibility provider. Therefore the UI deliberately reports company mapping as pending. It does not yet map account balances, entries, invoices, payroll, vacations, 13th salary, suppliers or taxes to canonical records.

The public Alterdata ePlugin documentation describes outbound accounting entry import, not the read-only PostgreSQL schema or its semantics. This connector must not be represented as a complete Alterdata integration until an authorized installation has validated schema access and the mappings. No private customer schema or production data was used in development.

## Company directory and eligibility

The public SDK defines `CompanyDirectoryProvider`, `CustomerEligibilityProvider` and validation of eligibility responses by fiscal identity. The core does not assume a vendor, infer status, or treat responses without origin as valid. A deployment must provide and authorize its own provider. The current Studio does not include an adapter for a deployment-specific eligibility source.

Missing, ambiguous, unknown or stale eligibility must never mark a company as active. No per-company Alterdata mapping is run until an authorized provider has returned validated active companies.

## Nibo finance

`pari_sdk.adapters.nibo.NiboFinancialConnector` normalizes financial schedules from documented `GET /empresas/v1/schedules`. The Studio host transport fixes the origin and route, resolves a Vault credential scoped to the connector instance, uses the `ApiToken` header, rejects redirects, limits response size and sanitizes failures. The adapter requires `financial.read`, a single configured Pari company, pagination up to 500 items and due-date ordering.

The adapter and transport have synthetic tests only. No Nibo token or real API was used. The connector does not replace bank statements, settlement events, partial-payment behavior or reconciliation items. Confirm the account/company scope and financial semantics against an authorized Nibo account before production use. Official references: [API schedules](https://nibo.readme.io/reference/listar-todos-agendamentos), [query guide](https://ajuda.nibo.com.br/pt-BR/articles/8684752-consultas-utilizando-a-api-do-nibo).

## Sprint 02 completion gate

Sprint 02 remains in progress until all of these are evidenced:

- an explicitly authorized eligibility provider supplies complete, fresh, unique company identities and active status.
- An authorized Alterdata PostgreSQL installation validates catalog visibility, company isolation and mappings for required modules and periods.
- A real authorized Nibo account validates authentication, company scope, paging and normalization.
- Failure, revocation, timeout, partial response and secret-handling checks pass in the packaged application.

Local synthetic tests and a successful build do not satisfy the real-source gate.


## Simplified desktop setup

Alterdata setup asks for a server/IP, PostgreSQL user and password. The password is stored in the OS Vault during setup. Advanced options expose the port (5432 by default), an optional database and TLS settings. With no database specified, discovery connects to postgres (or template1 as fallback) to enumerate connectable databases and saves a separate inventory for each. A failed database is reported separately; a partial discovery is not complete coverage. Database names participate in inventory fingerprints.

TLS defaults to require (encrypted, without certificate identity verification). Administrators can select verify-ca or verify-full. An explicit prefer compatibility option may use an unencrypted connection if the server has no TLS; use it only on a trusted network. No TLS downgrade is automatic. A PostgreSQL role must still permit login and SELECT. An application login is not guaranteed to be a PostgreSQL login.
