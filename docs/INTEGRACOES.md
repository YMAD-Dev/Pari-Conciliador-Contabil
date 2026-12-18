# Integrações da Sprint 02

Este documento separa implementação de contrato, integração de transporte e homologação real. Testes com fixtures provam somente o comportamento local do adaptador.

## Alterdata

A documentação pública do [ePlugin](https://eplugin.pack.alterdata.com.br/) descreve, entre outros recursos, envio de lançamentos para o eContador. Isso é um caminho de escrita/importação e não comprova todos os endpoints de leitura contábil exigidos pelo Pari. A central da Alterdata informa requisitos de acesso próprios e diz que as APIs não oferecem sandbox de homologação atualmente ([Portal do Desenvolvedor](https://www.alterdata.com.br/contabil/central-desenvolvedor)).

Este repositório não anuncia um conector Alterdata de leitura. Antes de implementar um adaptador, confirmar um contrato de leitura autorizado e homologar o schema na instalação de destino. Não usar escrita/RPA como substituto nem inferir a natureza de dados ou a convenção débito/crédito pelo nome ou pelo sinal sem validação.

A descoberta abrangente de schemas PostgreSQL segue o contrato em [DESCOBERTA_POSTGRESQL.md](DESCOBERTA_POSTGRESQL.md). O core deverá inventariar todos os objetos visíveis, classificar candidatos por módulo e manter mapas por empresa no armazenamento privado da implantação. A documentação e o código públicos são reutilizáveis; inventários, schema de cliente e vínculos empresariais não são publicados.
## Diretório e elegibilidade

O SDK público define `CompanyDirectoryProvider`, `CustomerEligibilityProvider` e a validação de respostas por identidade fiscal. O core não presume um fornecedor, não infere estado cadastral e não marca respostas sem origem como válidas. Cada implantação escolhe e autoriza seu provedor fora do core universal.

Resposta ausente, identidade ambígua, estado desconhecido ou resultado vencido não torna uma empresa elegível.

## Nibo — financeiro

`pari_sdk.adapters.nibo.NiboFinancialConnector` normaliza títulos recebidos e pagos no endpoint de agendamentos documentado como `GET /empresas/v1/schedules`. Usa a referência de credencial por meio de `AuthorizedJsonTransport`; o token não é entregue ao adaptador nem colocado na URL. O adaptador exige permissão `financial.read`, escopo de uma única empresa, limite de página até 500 e ordenação por vencimento.

O adaptador não substitui extrato bancário, itens de conciliação, eventos de liquidação ou documentação de pagamentos parciais. Esses schemas precisam ser confirmados antes de mapear movimentos para `Payment`/`BankTransaction`. O Nibo documenta a disponibilidade da API de Gestão Financeira no plano Premium, header `ApiToken`, paginação e limite de 500 registros ([guia oficial de consultas](https://ajuda.nibo.com.br/pt-BR/articles/8684752-consultas-utilizando-a-api-do-nibo); [API de agendamentos](https://nibo.readme.io/reference/listar-todos-agendamentos)).

## Transporte e execução

`AuthorizedJsonTransport` é somente um contrato para o host. O transporte seguro do Pari Studio ainda precisa resolver referências no cofre, fixar o host permitido, bloquear redirecionamento para outra origem e impor timeout/limite de resposta. Nenhuma API real foi chamada e nenhum conector foi habilitado no Studio.

## Gate para homologação

Para marcar a Sprint 02 como concluída, cada fonte planejada precisa de schema/escopos confirmados, transporte autorizado, normalização validada por contrato, testes com sandbox ou fonte de homologação autorizada, escopo por empresa, paginação, respostas parciais/ambíguas, erros sanitizados e evidência de teste. Fixtures sintéticas não satisfazem este gate.
