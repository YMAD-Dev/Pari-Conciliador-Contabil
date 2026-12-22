# Fases da conciliação

O fluxo separa o levantamento das fontes da conferência contábil. As fases de negócio são distintas das sprints de desenvolvimento.

| Fase | Etapa | Trabalho registrado |
|---|---|---|
| 0 | Levantamento de fontes | Decisão SEFAZ, consulta às fontes disponíveis, localização e coleta, confirmações e impedimentos |
| 1 | Mapeamento e inventário | Conteúdos verificados por hash, extração com checkpoint por documento, origens e limites |
| 2 | Padrões e escrituração existente | Contas e eventos existentes; padrões observados com referências, sem aprovação automática |
| 3 | Extratos e normalização | Índice dos fatos bancários canônicos, contas e origens, sem inventar cobertura ou saldos |
| 4 | Comparação e classificação | Deduplicação, correspondência e conferência pela engine sobre as evidências disponíveis |
| 5 | Consolidação e controles de liberação | Resultado dos controles, divergências, cobertura e pendências independentes |
| 6 | Entrega e publicação | Relatório técnico local com evidências e ressalvas; exportação, publicação externa e importação exigem suas operações/autorização próprias |

Concluir uma operação de inventário ou uma consulta não aprova a conciliação financeira. Referências históricas ausentes, padrões apenas observados, documentos ilegíveis e fontes não comprovadas continuam identificados. O relatório técnico pode ser entregue com ressalvas sem liberar importação.

## Fase 0

Ao criar uma automação, escolha a empresa, os anos, o modo e a decisão de consulta à SEFAZ. Autorizar a SEFAZ permite somente a consulta de distribuição já suportada, com certificado, intervalo e limites vigentes. Não autorizar registra a fonte como dispensada nesta execução e mantém as demais consultas.

As fontes configuradas são ordenadas por tipo: **BD Alterdata → Google Drive → OneDrive → SharePoint → rede/pastas locais → SEFAZ → Nibo**. Várias conexões do mesmo tipo permanecem individualizadas. O serviço de uma conexão Microsoft é obtido da configuração autenticada, sem depender do nome escolhido pelo usuário.

- **Individual:** uma fonte por vez, com lista em fila. A fonte atual retoma seu checkpoint até terminar ou exigir revisão. Uma falha ou um intervalo de espera não impede a consulta das fontes seguintes.
- **Simultâneo:** as fontes elegíveis iniciam unidades de leitura em paralelo, sem fila visual entre elas. Cada fonte tem conexão local de estado própria e o broker de rede correlaciona respostas pelo identificador da chamada. O processo mantém os limites de tempo/memória, permissões e pausa. O conjunto de conexões é limitado a quarenta fontes por execução.

O percentual da Fase 0 é a fração de fontes concluídas ou dispensadas, com pesos iguais. Uma pasta sem dados, **confirmada pelo usuário**, entra como concluída. Uma busca parcial, erro ou confirmação pendente não entra como concluída. A Fase 1 só começa após terminar o levantamento de todas as fontes disponíveis e validar a empresa. Isso não certifica cobertura contábil integral.

Uma fonte com erro pulsa em vermelho. Alertas e confirmações pendentes pulsam em amarelo. A etapa em processamento tem contorno azul; com movimento reduzido, os destaques ficam estáticos.

## Confirmações e mapeamento

Clique na fonte pendente para abrir o card suspenso. Ele identifica empresa e fonte e oferece **Confirmar informação** ou **Mapear documentos**. A confirmação de ausência vale apenas para aquela fonte e é reutilizada pelo prazo já registrado; não modifica consultas nas outras fontes.

O mapeamento navega somente na raiz já configurada, reutilizando a empresa e a conexão da automação. Não exige digitar novamente os identificadores. A pasta principal requer confirmação de exclusividade da empresa; uma pasta vinculada a outra empresa não é sobrescrita. A escolha é aplicada pelo coordenador no checkpoint e a identidade dos documentos continua sendo conferida separadamente.

## Histórico e API

Novas solicitações `workflow.create` usam o processo com Fase 0 mesmo quando `survey_mode` é omitido; nesse caso, o modo é individual. A interface oferece o modo simultâneo inicialmente. Valores aceitos: `parallel` e `sequential`.

Execuções antigas preservam seus checkpoints, resultados e grafo. **Aplicar fases 0 a 6** adota o novo processo sem apagar evidências ou relatórios anteriores. Alterações de modo exigem que não haja unidade em execução: pause, aguarde o checkpoint, altere o modo e retome. A troca de modo de um processo já atualizado conserva o progresso.

O snapshot acrescenta `survey` (fontes, percentual e fases) e `activities` (etapas realmente ativas ou em intervalo curto entre unidades). Ele não devolve tokens de reserva ou credenciais. Os artefatos das fases ficam na base privada do projeto.
