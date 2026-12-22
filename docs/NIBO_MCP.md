# Nibo Contador via MCP

Pari Studio connects directly to the official Nibo Contador endpoint:

`https://mcp-contador.nibo.com.br/mcp`

Source: [Nibo official connection guide](https://www.nibo.com.br/mcp-nibo-chatgpt). This is Nibo Contador / Obrigacoes Plus, separate from the legacy financial schedules REST adapter. The REST adapter is no longer offered in the catalog; existing configurations remain labeled as legacy and are never converted into MCP authorizations.

## Connect

1. Open Integracoes, select the catalog and add Nibo Contador (MCP).
2. Click Conectar minha conta Nibo.
3. Complete login and consent on the official Nibo page opened in the system browser.
4. Return to Pari. Successful MCP initialize and tools/list change the status to connected.
5. Consultar clientes invokes only listar_clientes (or list_clients), when announced by the server. In a reconciliation workflow, the fixed read allowlist additionally permits listar_documentos_recebidos, listar_protocolos, baixar_arquivo_documento_recebido and baixar_arquivo_protocolo. Write tools are never callable. Listing tools does not execute them.

No manually entered token or internal company identifier is required. This desktop authorization is independent from any ChatGPT connector. Account and company scope are determined by the Nibo authorization and upstream MCP tools.

## Protocol and credential handling

- Official TypeScript MCP SDK 1.32.3 (MIT), bundled as a production dependency.
- RFC 9728 protected-resource metadata points to https://passport.nibo.com.br. Authorization server discovery and dynamic client registration precede OAuth authorization code with PKCE S256.
- Ephemeral loopback HTTP callback at localhost with random state and exact validation. The server binds only to localhost. Remote MCP and OAuth endpoints use HTTPS.
- Deployment verification found the Nibo gateway rejects a 127.0.0.1 redirect URI at dynamic registration (HTTP 403) but accepts localhost (HTTP 201). Pari uses localhost.
- Registration information and tokens are stored as instance-scoped encrypted credentials in the OS Vault. Authorization codes and PKCE verifier remain temporary in the desktop host. Tokens are never exposed to the renderer or Python engine.
- Existing registered loopback port is reused after restart where available. If occupied, new registration and authorization are required. SDK handles refresh using the stored registration and token issuer.
- Disconnect deletes local tokens and closes the local session. This is not a claim of remote authorization revocation; manage authorized applications in Nibo as well. Revoking the OAuth entry through the Vault also disconnects the local client.
- Discovery and token requests are restricted to the official MCP and Passport origins, with redirects rejected and request timeouts. The browser authorization URL is accepted only at the official Passport origin.
- Cancelling consent, wrong state, timeouts, unavailable tools or upstream failure do not produce a connected status.

## Evidence and limits

Synthetic host tests cover state rejection, allowed origins, PKCE, registration, code exchange, MCP initialize, tools listing, client read allowlist, secret-free status and local disconnection. UI tests ensure there is no manual company ID or password/token field.

Real public discovery, dynamic registration, user-authorized OAuth, authenticated MCP initialization, tool discovery and one page of client queries were verified in the packaged desktop app. The evidence remains private. This validates the implemented connection and client-read path; it does not claim every Nibo tool, token-expiry scenario or complete client pagination is implemented.

The provider may deny registration or authorization for account/plan/policy reasons. Pari does not reuse ChatGPT tokens and does not request the user's Nibo password. The user enters credentials only on the provider login page.

## Workflow collection

The [visual coordinator](WORKFLOW.md) confirms exactly one client by the selected company's CNPJ, then visits received documents and paginated protocols for each requested month. It preserves file IDs, period and content hash as provenance. A signed download URL is consumed immediately over HTTPS at allowed Nibo/storage origins, with no redirects, bearer forwarding or URL persistence. Files are bounded to 16 MiB. Unsupported formats remain pending.

Background restore reuses the Pari's own stored OAuth registration and tokens. It never starts a new registration or opens a consent browser silently; unavailable authorization blocks the node with a reconnect instruction. Cancellation and credential revocation are rechecked before subsequent requests and ingestion.

Tests validate the download and protocol paths with synthetic responses. A bounded real exact-CNPJ lookup and one received-document month were checked; that month returned an empty list. This is not evidence of a successful real file download or complete collection of a customer's history.

That bounded response-format check used the authorized Nibo connector available to the development session. It does not replace file-collection homologation with the Pari's own OAuth session. The Pari's own OAuth initialization and initial client-read path were separately verified in the earlier packaged integration.
