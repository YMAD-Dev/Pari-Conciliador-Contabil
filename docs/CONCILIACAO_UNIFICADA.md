# Conciliação por solicitação única

Requisito central do produto, confirmado pelo responsável em 21/12/2026. Estado: especificado; execução integrada ainda em desenvolvimento nas Sprints 05–08.

## Experiência esperada

O usuário solicita, por exemplo: **“Conciliar os bancos da empresa X nos anos 2024 e 2025.”** A empresa precisa ser identificada sem ambiguidade. O escopo abrange as contas bancárias identificadas dessa empresa nos períodos solicitados; o usuário pode restringir contas ou datas quando desejar.

Depois da configuração inicial das conexões e permissões, uma solicitação inicia uma execução persistente. O Pari descobre as fontes disponíveis, busca as evidências, faz a conciliação e apresenta o resultado. O usuário acompanha o progresso em um único lugar, sem precisar iniciar separadamente cada conector ou lote. Ações necessárias por credencial vencida, permissão ausente ou ambiguidade documental ficam vinculadas à mesma execução.

## Comportamento obrigatório

1. Resolver a identidade exata e a elegibilidade vigente da empresa. Registrar empresa, período, contas, autorização e identificador estável da execução; nunca ampliar para outra empresa por nome semelhante.
2. Inventariar todas as fontes configuradas e autorizadas na instalação. Consultar cada fonte aplicável: escrituração, plano de contas, saldos e histórico; extratos e arquivos bancários; sistema financeiro; documentos fiscais; folha, impostos e demais evidências relevantes em pastas locais/de rede, unidades sincronizadas e serviços conectados. Fornecedores são opcionais: a engine usa contratos genéricos.
3. Registrar por fonte e período o que foi consultado, recebido, indisponível, não aplicável ou incompleto, com motivo e origem. Uma falha localizada não impede trabalho independente nas outras fontes; também não permite declarar cobertura total.
4. Percorrer páginas e lotes automaticamente dentro do escopo autorizado, respeitando limites, intervalos oficiais e validade das credenciais. Persistir checkpoints, aguardar quando necessário e retomar sem repetir efeitos. Cancelamento interrompe novas tarefas e preserva as evidências já obtidas. Isso é requisito do coordenador futuro; a coleta fiscal atual ainda solicita cada lote explicitamente.
5. Extrair dados com proveniência verificável, deduplicar mantendo todas as origens e reconciliar por banco, conta, mês e ano. Incluir continuidade entre exercícios e evidências de abertura anteriores quando necessárias, sem presumir saldos ausentes.
6. Relacionar movimentos bancários, escrituração e documentos, incluindo relações um-para-muitos e muitos-para-um, provisão, baixa, retenções e folha documentadas. Consultar lançamentos existentes antes de propor correção. Valores iguais ou nomes parecidos, sozinhos, não comprovam correspondência.
7. Separar acesso documental de titularidade contábil: uma nota acessível ao escritório por autorização de terceiros não vira operação do escritório. Vínculos ambíguos exigem revisão e não contaminam outra empresa.
8. Entregar conciliações comprovadas, divergências, itens sem correspondência, documentos faltantes e cobertura por fonte/conta/período, com acesso às evidências e histórico. Falta de arquivo não equivale a ausência de movimento ou valor zero. Regras documentais congeladas pelo responsável permanecem respeitadas.
9. Avançar sozinho nas etapas cujas condições estejam satisfeitas. Pedir intervenção somente para impedimentos reais ou decisões que exijam autorização, preservando o contexto. Gerar resultado e propostas não autoriza escrever lançamentos ou correções nos sistemas de origem.

## Distribuição por sprint

| Sprint | Responsabilidade para este fluxo |
| --- | --- |
| 05 | Contratos da solicitação e dos resultados, extração, identidade, deduplicação, correspondência e validação contábil entre fontes e exercícios |
| 06 | Coordenador persistente de fontes e tarefas, paginação/lotes, limites, checkpoints, cancelamento, retomada, invalidação e progresso unificado |
| 07 | Transformar pedido em linguagem natural em escopo tipado e executável, usando o mesmo coordenador da interface gráfica |
| 08 | Notificações de impedimentos, perguntas com contexto e retomada da execução após resolução |

## Aceite integrado

Uma única solicitação de empresa e dois exercícios deve percorrer fontes heterogêneas e múltiplas páginas/lotes sem comandos manuais por conector. A homologação deve demonstrar evidência duplicada em fontes diferentes, documento de terceiros, documento ausente, ambiguidade, saldo divergente, credencial indisponível, intervalo remoto obrigatório e interrupção/retomada. O resultado deve preservar escopo, centavos, origem, cobertura e pendências, sem duplicar movimentos nem declarar fechamento indevido.

Concluir uma sprint técnica não comprova, por si só, esse aceite integrado. A capacidade só pode ser anunciada como pronta depois de demonstrada no aplicativo empacotado.
