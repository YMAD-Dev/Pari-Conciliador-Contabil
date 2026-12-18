# Company directory and private source context

The desktop Alterdata connection offers Empresas e fontes. Its data comes from a reviewed deployment profile and the private versioned catalog, rather than fixed customer table names in the universal core.

## Behavior

- Import a JSON profile for the source instance. It identifies the database, directory table and code/name/tax-ID columns, schema module labels, reviewed table families and explicit shared-table company columns. Profiles contain identifiers and rules only: no SQL expressions, code or credentials.
- Updating the directory reads only the three configured directory fields in a read-only session. Preserve original company codes. Validate CPF/CNPJ checksum and uniqueness; duplicates or invalid identities cannot become eligible by a similar name.
- A database catalog containing multiple databases is selected by database name, avoiding accidentally using an empty maintenance database inventory.
- The company map distinguishes reviewed suffix rules, reviewed shared-company columns and unreviewed candidates. It preserves candidate tables that may contain third-party references; those references never prove ownership. Reviewed suffix families belonging to another company are excluded.
- Contexts include database, schema, relation, module, entity candidate, scope and available date columns. Unknown semantics remain explicit. This metadata does not establish row counts, available date intervals or accounting interpretation.
- Company maps are saved privately with source/profile fingerprints. Result pages contain at most 200 locations to stay within the desktop bridge size limits.
- Directory snapshots, profile versions and eligibility snapshots preserve history. Changing a profile invalidates the current directory/eligibility while retaining those snapshots. Refreshing a directory requires eligibility newer than the directory observation.

## Eligibility

Only a trusted provider integration may call SourceContextService.apply_eligibility. It is not exposed as an arbitrary JSON import in the renderer. It must supply complete, fresh, unique fiscal-identity decisions for the configured provider, including timestamps and evidence digest. The provider is configured in the private profile.

Missing, unknown, expired, ambiguous or inactive responses do not enable collection. A valid checksum means a syntactically valid directory identity, not a verified active customer. Eligibility comes from the source designated by the deployment owner.

## Aggregates

Consultar contagens e periodos is disabled until the company is currently eligible. The backend repeats this check before opening the source session and before each query. Only reviewed company-owned locations are queried; candidates are excluded. Shared-table company values are parameterized, and identifiers are quoted from the reviewed catalog.

Aggregates return row counts and min/max values for date fields, not employee records, invoices or posting rows. Each query uses a savepoint and bounded statement timeout. A failed table makes the result partial. Counts and date intervals are not trial balances or completed reconciliations.

## Reviewed linked sources

Profiles may optionally contain `linked` rules for a single key lookup from an already reviewed company-scoped shared relation. Each rule defines `entity`, `source_relation`, `source_company_column`, `source_key`, `target_key`. The source company column must match the profile's existing shared rule, and both keys must exist in the captured catalog. Missing columns leave the target as an uncollectable candidate.

Aggregate queries bind company values in a subquery and limit the target to keys assigned to that company. This supports shared catalogs such as a company's assigned chart of accounts without querying an entire global catalog. There is no arbitrary SQL, executable profile code or automatic join inference. These rules require deployment-specific review and live validation.

For the desktop activity flow, see [Private customer activity provider](ELIGIBILITY_PROVIDER.md).

## Classificações documentadas por implantação

O perfil pode definir `dimensions` por entidade de fonte. Cada dimensão declara `label`, `column`, `labels` (código exato → descrição), `evidence_sha256` e `notes`. São aceitas até duas dimensões por entidade e 32 códigos por dimensão. O perfil exige evidências rastreáveis; o hash identifica a referência revisada, sem substituir sua validação de negócio.

Os resumos consultam apenas contagens por código dentro do mesmo escopo de empresa. A elegibilidade é conferida antes de cada consulta, com identificadores citados e valores de empresa parametrizados. Nenhuma regra contém SQL executável. Valores desconhecidos e nulos permanecem sem classificação; não há categoria padrão implícita.

Colunas ausentes, tipos incompatíveis, excesso de categorias ou mudança no total de registros tornam a classificação parcial. O resultado mantém códigos, contagens, estado e hashes de evidência. Consultas entre momentos diferentes podem observar alterações da fonte; divergências são registradas, sem ajustar números para forçar igualdade. Regras específicas de fornecedor e documentos de clientes permanecem privados.

O modo opcional `sign` aceita colunas numéricas e rótulos para `negative`, `positive` e `zero`. A consulta usa uma expressão fixa, sem SQL no perfil, e retorna somente contagens. Valores nulos ou não finitos permanecem sem classificação. O significado contábil de cada sinal precisa ser comprovado na implantação; o mecanismo não define uma convenção universal de débito/crédito nem converte valores em centavos.

## Private installation boundary

Perfis podem declarar `family_links` para consultar terceiros referenciados em uma família de documentos com sufixo de empresa já revisada. Cada regra informa `target_relation`, `source_family`, `source_key`, `target_key` e `source_filter` com `column`/`equals`. O motor resolve o sufixo exato da empresa e parametriza a igualdade; não aceita SQL no perfil. Uma família não revisada não pode autorizar um vínculo. O mesmo cadastro pode aparecer em papéis diferentes, com contagens separadas e potencial sobreposição; não somar essas contagens como terceiros únicos.

Os vínculos também verificam as referências da origem dentro do escopo da empresa. Referências nulas ou sem correspondência no destino tornam a fonte parcial; os registros encontrados continuam disponíveis no resumo. A interface apresenta contagens, classificações e lacunas, com o JSON recolhido em detalhes técnicos. Um cadastro global de terceiros não passa a pertencer exclusivamente à empresa por ser referenciado por ela.

Profiles, fiscal identities, directory contents, source inventories, coverage snapshots and credentials stay out of the public repository. A profile imported by a deployment operator does not establish universal vendor schema semantics. The public core provides the mechanism and contract. A particular provider, source profile and business mappings need separate live validation.
