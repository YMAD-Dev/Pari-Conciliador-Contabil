# Leitura contábil canônica

Conectores contábeis implementam `AccountingSystemConnector` e entregam `SyncPage` validada pelo SDK. Cada leitura exige organização, instância, empresa e permissões explícitas. A implantação também deve confirmar a elegibilidade vigente e o vínculo entre a empresa e suas fontes.

## Lançamentos

Cada `AccountingEntryComponent` informa uma conta, lado contábil, valor positivo em centavos inteiros e evidências. Um lançamento pode ter vários componentes. Não criar uma contrapartida para completar uma origem incompleta nem duplicar os componentes que a fonte já fornece. Identificadores devem permanecer estáveis quando o mesmo registro é consultado novamente; o hash de evidência identifica sua versão.

O conector deve comprovar a chave que agrupa componentes, a convenção de sinais e a unidade monetária. Valores fracionários de centavo não podem ser arredondados silenciosamente. Um lançamento cuja origem não permita fechar débitos e créditos deve ser recusado ou colocado em quarentena explícita, preservando o motivo.

`accrual_period` identifica o período contábil declarado pelo mapeamento revisado. Caso a origem use o mês da data de escrituração, essa política deve ser explícita. Isso não permite deduzir a competência de uma folha ou documento fiscal, nem a data de pagamento bancário. Vínculos bancários só podem ser preenchidos quando comprovados.

## Balancetes

Em `TrialBalance.balances`, o valor assinado representa o saldo final da conta: **devedor positivo e credor negativo**. Zero é um valor conhecido; ausência de dado não equivale a zero. A implantação deve traduzir a convenção da fonte para essa representação e registrar a data de corte na proveniência.

Campos acumulados não podem ser somados entre datas como movimentos do período. A hierarquia do plano e as regras para compor contas sintéticas precisam ser comprovadas. Somar contas analíticas e seus totais sintéticos novamente causa duplicidade. Um conector pode trabalhar com saldos analíticos observados e manter a hierarquia no contexto do plano, deixando explícito quais contas possuem valores na origem.

## Qualidade, limites e homologação

Uma página canônica válida comprova tipos, escopo e proveniência; a cobertura e a qualidade da origem precisam ser verificadas separadamente. Códigos desconhecidos, referências ausentes e componentes incompletos devem permanecer identificáveis. O resultado de uma consulta não significa conciliação concluída.

Conectores iniciais podem limitar o período e o número de registros. Devem recusar escopos maiores ou implementar paginação que preserve grupos completos; nunca devolver um recorte truncado como se fosse completo. A homologação deve incluir leituras reais autorizadas, casos incompletos e valores comparados com documentos de referência. Pré-visualizações em uma área de homologação não são importadas automaticamente para conciliações operacionais.

Este documento esclarece a interpretação dos modelos existentes, sem alterar os campos do schema `1.0.0`. Regras, tabelas, credenciais e evidências particulares de uma implantação permanecem fora do repositório público.
