# Descoberta de schema PostgreSQL para fontes contábeis

## Objetivo

O Pari deverá descobrir o catálogo completo de uma instalação PostgreSQL autorizada e produzir um mapa persistente por implantação e por empresa. O mecanismo é genérico para qualquer escritório; inventários, identificadores de empresas, endereços, credenciais e resultados de cada cliente permanecem privados na instalação.

A descoberta cobre schemas, tabelas, views e materialized views acessíveis ao usuário somente leitura, incluindo estruturas ligadas a contabilidade, fiscal, departamento pessoal, folha, fornecedores, férias, 13º salário, tributos e módulos que ainda não tenham um mapeamento semântico conhecido. Tabelas desconhecidas também entram no inventário, com estado `unmapped`; não são descartadas.

## Fluxo de descoberta

1. **Conectar com privilégio mínimo.** A conexão é configurada no host local, com segredo mantido no cofre do sistema operacional. A role do banco deve ser somente leitura e limitada ao host/database necessários. A interface nunca recebe a senha depois do cadastro.
2. **Inventariar metadados.** Enumerar schemas e relações permitidas em `pg_catalog`/`information_schema`: nome, tipo de relação, colunas e tipos, nulabilidade, chaves primárias/estrangeiras, índices, comentários disponíveis e relações entre objetos. Não inferir semântica contábil apenas pelo nome.
3. **Classificar candidatos.** Aplicar regras genéricas versionadas por padrões de colunas, chaves e relações para sugerir módulo e entidade. Registrar evidências, confiança e versão da regra; itens ambíguos ou sem regra ficam pendentes de revisão.
4. **Resolver empresas elegíveis.** Cruzar o diretório contábil com a resposta atual do provedor de elegibilidade usando CNPJ normalizado e identidade fiscal verificada. Só empresas confirmadas ativas recebem varredura de dados por empresa. Preservar empresas inativas e seus mapas históricos, mas não iniciar coleta nova para elas.
5. **Mapear presença por empresa.** Para cada empresa ativa, identificar tabelas e relações que podem conter seus registros, validar filtros de escopo por chave inequívoca e registrar cobertura por módulo, períodos disponíveis e contagens agregadas quando tecnicamente seguro. Se a propriedade dos registros não puder ser provada, marcar `ambiguous` e bloquear extração daquele objeto.
6. **Construir o contexto local.** Persistir inventário, candidatos, vínculos por empresa, cobertura, lacunas, evidências técnicas, versão do schema e horário da descoberta no banco local privado do Pari. Atualizar como nova versão; nunca apagar silenciosamente mapas anteriores.
7. **Revisar e sincronizar.** Antes de extrair documentos ou dados pessoais, apresentar cobertura, módulos, períodos, tabelas sem mapeamento e escopos. Operações de leitura de conteúdo devem passar por permissões específicas e trilha de auditoria.

## Dados que não entram no inventário público

O repositório open source contém o mecanismo de descoberta, contratos, taxonomias genéricas e regras publicáveis. Não contém dumps de schema de clientes, nomes de empresas, CNPJs, endereços de rede, usuários, credenciais, amostras de linhas, documentos, saldos ou mapas por cliente. O inventário de cada instalação é dado privado e deve ficar fora do Git e de pastas sincronizadas. Compartilhar regras genéricas ou schemas sanitizados para melhorar o produto exige revisão explícita que impeça reidentificação.

A descoberta inicial deve privilegiar metadados e contagens agregadas. Não executar `SELECT *`, amostragem de linhas nem leitura ampla de folha/fiscal por conveniência. Consultas de conteúdo são uma etapa posterior, autorizada, limitada à empresa e finalidade, com colunas e períodos mínimos.

## Contexto mínimo por empresa

- Identidade fiscal verificada e identificador original da fonte;
- estado de elegibilidade, origem, momento e validade da confirmação;
- objetos candidatos por módulo, relação e caminho de junção;
- chaves/filtros usados para provar o escopo e resultado da validação;
- campos semânticos mapeados e evidências/confiança;
- períodos encontrados, cobertura e contagens agregadas;
- objetos desconhecidos, ausentes, ambíguos e erros;
- versão do schema e das regras, data, duração e responsável pela execução.

Valores pessoais, folhas nominais, notas e lançamentos não são copiados para o contexto de descoberta; são lidos apenas por fluxos de extração autorizados.

## Critérios de aceite

- Inventário integral das relações visíveis à role autorizada, inclusive objetos sem classificação;
- isolamento demonstrado entre empresas e bloqueio de objetos sem chave de escopo comprovada;
- cruzamento de elegibilidade por identidade fiscal, sem tratar ausência ou ambiguidade como ativo;
- cobertura e lacunas por módulo e período consultáveis no contexto local;
- reconexões geram versões comparáveis e preservam histórico;
- cancelamento, revogação e falhas não deixam credenciais ou consultas em logs;
- testes sintéticos com schemas variados, módulos desconhecidos, chaves ausentes, colisões, alterações de schema e respostas de elegibilidade incompletas;
- homologação real somente em instalação autorizada, sem usar dados de cliente nos testes públicos.

A descoberta de catálogo, isoladamente, não comprova que todas as tabelas foram entendidas nem que seus dados foram extraídos corretamente. A conclusão exige cobertura explícita e revisão dos objetos ambíguos.


## Status in Pari Sprint 02

O SDK oferece inventário do catálogo, consultas limitadas por empresa e persistência privada dos contextos e versões. O Studio configura a conexão PostgreSQL somente leitura e permite importar um perfil revisado de diretório, escopo e significados. O modo TLS é explícito; a opção de compatibilidade `prefer` pode resultar em uma conexão sem criptografia quando o servidor não oferece TLS.

O provedor privado de atividade usa configuração nativa, credencial protegida no Cofre e renovação explícita. A interface exibe, por padrão, apenas empresas com identidade fiscal única e confirmação vigente. As consultas agregadas repetem a validação de atividade no backend e retornam contagens, períodos, classificações documentadas e lacunas de referência. Veja [contexto de fontes](SOURCE_CONTEXT.md) e [provedor de atividade](ELIGIBILITY_PROVIDER.md).

Heurísticas continuam sendo candidatas; códigos desconhecidos, relações sem escopo e valores sem significado comprovado não recebem interpretação automática. O resumo de fontes não normaliza lançamentos ou balancetes para os modelos canônicos e não representa uma conciliação concluída. Testes públicos usam dados sintéticos; perfis, documentos e homologações reais permanecem privados.
