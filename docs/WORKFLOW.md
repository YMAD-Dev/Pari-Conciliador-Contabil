# Automação visual da conciliação

Em **Conciliações → Nova automação**, escolha uma empresa ativa e os exercícios. O canvas acompanha as etapas executadas pelo coordenador local. Clique em um nó para consultar progresso, impedimentos, evidências e relatório. A opção **Lista** oferece as mesmas ações e é a visualização inicial em telas pequenas.

O processo atual tem [Fases 0 a 6](PROCESS_PHASES.md), começando pelo levantamento das fontes. No formulário, escolha busca simultânea ou individual e confirme a decisão sobre SEFAZ. A Fase 0 possui percentual próprio; ausência confirmada de uma fonte conta como concluída, enquanto erros e decisões pendentes aguardam revisão. As outras fontes continuam sendo consultadas.

![Automação com dados exclusivamente sintéticos](images/workflow-pipeline.png)

```mermaid
flowchart LR
  A[Empresa e autorização] --> B[Escrituração]
  A --> C[Pastas vinculadas]
  A --> D[Nibo MCP]
  A --> E[Distribuição fiscal autorizada]
  B --> F[Extrair e conferir]
  C --> F
  D --> F
  E --> F
  F --> G[Validar conciliação]
  G --> H[Relatório com evidências e pendências]
```

## Preparar as fontes

O fluxo ocupa toda a área interna da janela, inclusive o espaço antes reservado ao título, caminho e avatar. A barra compacta na parte inferior reúne empresa, exercícios, estado, ações e atividade recente. **Ocultar controles** recolhe a barra; **Expandir controles** a reabre. **Menu** abre a navegação geral sobre o canvas. Os demais módulos mantêm sua navegação habitual.

As ligações são pontilhadas, com pontos luminosos que percorrem o trajeto e pulsam, conforme as referências visuais **AI Agent Pipeline** e **Animated Beam** fornecidas ao projeto. Os pontos representam etapas em execução e param ao pausar o fluxo ou perder a atualização. A preferência do sistema por movimento reduzido mantém as conexões estáticas. Os contadores e a atividade recente vêm da execução persistida; não há métricas simuladas no fluxo real. A lista continua disponível para teclado e telas pequenas.

A etapa em processamento recebe um contorno azul pulsante. Como um lote pode terminar antes da próxima atualização da tela, o coordenador também informa a atividade **entre lotes**: a etapa permanece destacada com “Em processamento · próximo lote” enquanto o próximo lote está pendente e há progresso recente. Esse sinal expira após oito segundos sem nova atividade; pausa, bloqueio, dependências pendentes e encerramento retiram o destaque. O sinal visual não altera o estado persistido da fila nem aprova resultados. Com movimento reduzido, o contorno fica estático.

As confirmações de pasta mostram **Empresa** e **Fonte consultada**. Confirmar ausência no OneDrive, por exemplo, refere-se apenas à pasta dessa empresa naquele repositório configurado; não desativa Alterdata, Nibo ou rede. Quem já sabe que não há pasta pode confirmar durante uma busca sem erros, encerrando a varredura daquela fonte. Falha de acesso continua separada de ausência, e nenhuma declaração de pasta ausente aprova a conciliação financeira.

1. Em **Integrações**, configure a conexão contábil, seu perfil de leitura revisado e a confirmação de atividade das empresas. O perfil é privado e depende da instalação do sistema contábil; descoberta de tabelas não substitui revisão da semântica.
2. Em **Documentos**, adicione os repositórios. O fluxo [localiza as pastas da empresa](FOLDER_DISCOVERY.md) por nome, similares e indícios documentais: vincula uma opção compatível, pede escolha quando há alternativas e confirma ausência com você. Vínculos manuais continuam disponíveis. A coleta percorre as pastas vinculadas, inclusive subpastas e páginas. Google Drive para computador usa os arquivos disponíveis no Windows. OneDrive/SharePoint usam a autorização própria do Pari e a pasta selecionada.
3. Conecte a conta em **Nibo Contador (MCP)** para consultar documentos recebidos e protocolos por CNPJ exato e competência. A autorização de outro aplicativo não autentica o Pari.
4. Para uma nova consulta SEFAZ, vincule certificado e assinale a autorização na solicitação. Sem essa autorização, os documentos já recebidos continuam disponíveis. Intervalos obrigatórios e revisão de sequência compartilhada continuam valendo.

Fontes sem vínculo, perfil, permissão, credencial ou capacidade de leitura ficam identificadas no fluxo. Outras fontes prosseguem. Nenhuma consulta vazia comprova ausência de movimento.

## Execução, retomada e mudanças

O coordenador executa com o Pari aberto, em processos limitados e com no máximo duas unidades simultâneas. SQLite guarda as etapas, dependências, posições, revisões e checkpoints. Fechar o aplicativo interrompe o trabalho; ao reabri-lo, uma tarefa que perdeu seu processo aguarda a expiração da reserva, de até três minutos, e retoma o checkpoint.

**Pausar** impede novas unidades. **Cancelar** encerra o acompanhamento e impede novas leituras; uma operação já iniciada pode terminar de guardar seu checkpoint. **Retomar** reutiliza o progresso salvo. **Atualizar fontes e revalidar**, nos detalhes da etapa, solicita nova coleta nas fontes configuradas.

Mudanças nas configurações ou nas evidências já preparadas invalidam os resultados dependentes e preservam os relatórios anteriores. Novas fontes habilitadas entram no grafo. Arquivos acrescentados diretamente a uma pasta remota exigem **Atualizar fontes e revalidar**; esta versão não afirma monitoramento contínuo de todos os provedores. Alterações na posição dos nós não alteram as dependências de execução.

Cada arquivo é verificado por hash. A extração tem checkpoint por documento e cache por empresa, conteúdo, formato e versão do parser. Uma interrupção conserva os documentos concluídos. A finalização reconfere a integridade dos arquivos privados. O histórico da engine anterior é preservado como execução arquivada, sem presumir que houve coleta de fontes.

## Resultado e limites

Uma etapa verde indica que aquela operação terminou. **Conciliação comprovada** exige os gates contábeis aprovados e movimentos bancários identificados. Sem extrato, identidade da conta, referência, saldo ou cobertura comprovada, o resultado permanece **Aguardando dados ou revisão**. O relatório JSON preserva as ressalvas e pode ser exportado nos detalhes, para um nome de arquivo novo.

O leitor contábil SQL usa somente relações e colunas de um perfil revisado, transação somente leitura, empresa e anos exatos. Pagina até cinquenta grupos completos por unidade. Grupos incompletos, desbalanceados, com contas fora do plano ou valores inválidos ficam em quarentena; não são completados por diferença. A política de contas analíticas atribuídas à empresa serve à conferência de escrituração existente e não autoriza novos lançamentos. Vínculo bancário exige mapa explícito revisado.

O Nibo usa uma lista fixa de ferramentas de leitura e baixa arquivos por links temporários, sem persistir seus endereços assinados. Formatos não suportados e limites excedidos exigem revisão. A implementação de download foi validada com respostas sintéticas. A verificação real delimitada do formato, pelo conector autorizado disponível à sessão de desenvolvimento, retornou lista vazia; ela não comprova download pelo OAuth próprio do Pari.

Limites atuais: até dez exercícios, quarenta fontes, mil documentos e 512 MiB de documentos por execução, 16 MiB por arquivo, cem mil fatos; até cem páginas por PDF e dez páginas que precisem de OCR por documento. Relatórios e estados não representam aprovação fiscal de assinatura nem pacote de fechamento autorizado. O Pari não escreve lançamentos nos provedores. Veja [engine](ENGINE.md), [Nibo](NIBO_MCP.md) e [contrato unificado](CONCILIACAO_UNIFICADA.md).

## Validação reproduzível

`npm run test:engine -- <release>` verifica a jornada do aplicativo portátil com fontes sintéticas: dois exercícios, pasta com subpasta, origens duplicadas, partida múltipla, pausa/reabertura/retomada, layout persistido, fonte bloqueada sem parar as demais, importação adicional, invalidação automática, OCR Windows e exportação auditável. Os testes unitários verificam reserva expirada, cache e integridade, autorização, perfis e estados. Isso não comprova fechamento contábil de uma empresa real.
