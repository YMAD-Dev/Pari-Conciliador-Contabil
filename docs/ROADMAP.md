# Roadmap universal revisado

Este roteiro define a ordem do produto: núcleo e SDK precedem integrações específicas. Fases dependentes não são declaradas prontas por existirem apenas como protocolo. O código, os testes e os limites documentados de cada entrega devem ser avaliados separadamente da homologação de uma implantação privada.

O fluxo central é uma [conciliação por solicitação única](CONCILIACAO_UNIFICADA.md): informar empresa e anos deve iniciar a busca automática em todas as fontes configuradas, autorizadas e aplicáveis, seguida da conciliação e da apresentação de evidências e pendências. A engine da S05, o coordenador da S06 e a entrada em linguagem natural da S07 devem atender ao mesmo contrato de execução; o aceite integrado permanece pendente até sua homologação.

| Sprint | Dependências | Entrega e critério de aceite |
| --- | --- | --- |
| 00 — arquitetura universal | Referências autorizadas | Modelos, SDK, fronteiras, configurações/cofre definidos, pacote, repositórios e licença; testes executáveis sem provedor privado |
| 01 — fundação portátil | 00 | Studio React/TypeScript com host desktop, design autorizado, configuração toda gráfica, cofre do SO, onboarding, central de conectores, dados sintéticos, instalação limpa e atualização |
| 02 — conectores iniciais | 01 | Fonte contábil autorizada, diretório/eligibilidade, financeiro, testes contratuais com schemas e permissões reais; adaptadores privados externos |
| 03 — documentos e Microsoft 365 | 01, 02 | Local/SMB, Graph, SharePoint/OneDrive como entrada e saída, interface de navegação e fila persistente com recibo verificado |
| 04 — aquisição fiscal | 02, 03 | Certificados e provedor de senha de planilha protegida, worker fiscal versionado, documentos fiscais, autorização e cobertura |
| 05 — engine contábil | 02, 03, 04 | Parsers/OCR seletivo, identidade estável, deduplicação, múltiplos, provisão/baixa, retenções, folha, saldos e validação documental |
| 06 — workflow visual | 05 | Grafo persistente, gates mensuráveis, avanço automático quando todos passam, invalidação de dependentes, checkpoints, canvas e modo lista acessível |
| 07 — AI Bridge e MCP | 01, 06 | Chat, sessões próprias, streaming de atividade sanitizada, cancelamento, ferramentas tipadas com escopo e aprovações; sem expor raciocínio privado nem shell irrestrito |
| 08 — notificações e analytics | 06, 07 | Perguntas bloqueantes, notificações nativas, retomada validada, uso/custos reais, exportação e métricas auditáveis |
| 09 — assistente 3D | 01, 06 | Modelo e rig reais, estados por eventos, redução de movimento e fallback acessível; imagens não equivalem a GLB funcional |
| 10 — auditoria e distribuição | 03 a 09 | Pacote operacional completo, histórico portátil, comparação/restauração autorizada, backup próprio, assinatura, instalação/atualização e homologação |
| 11 — evolução multiusuário | 10 | Persistência/isolamento concorrente, perfis e recuperação de desastre comprovados |

Core alvo inclui engine, validação financeira, documentos/fiscal, workflow visual, AI Bridge, MCP, notificações, configuração/cofre, auditoria, analytics, exportação, ciclo de vida de conectores, UI e atualização. Cada módulo deve continuar substituível por contratos genéricos. Novas ideias não ultrapassam predecessores.

A Sprint 07 implementa o [Assistente e AI Bridge](AI_BRIDGE.md): conversas locais,
pedidos com esclarecimentos, propostas aprováveis e o mesmo workflow. Inclui
interpretação local de comandos, configuração opcional da OpenAI no host,
atividade pública incremental, cancelamento e servidor MCP stdio de propostas e
acompanhamento com escopo por conexão. O modelo externo depende da chave/modelo
da instalação; testes de transporte sintéticos não homologam uma conta API real.

Implementação da Sprint 03: o Studio permite configurar pastas locais/de rede e Google Drive para computador, além de OneDrive/SharePoint pela API, com autenticação própria e pastas delimitadas. Inclui navegação, vínculos com empresas, índice recursivo/incremental de metadados, preparação de documentos e fila de saída com revisão e recibos verificados. Cada instalação precisa homologar suas permissões e fontes. Consulte o [guia de documentos](DOCUMENTOS.md).

## Critérios obrigatórios do produto

A Sprint 05 adiciona a [engine contábil](ENGINE.md) sobre evidências disponíveis: solicitação tipada por empresa/exercícios, formatos delimitados, OCR local seletivo, deduplicação, correspondência com múltiplos, saldos e suporte documental, persistência e relatório. A [Sprint 06](WORKFLOW.md) conecta essa engine ao canvas e ao coordenador persistente, com leitura contábil revisada, pastas vinculadas, Nibo MCP e lotes fiscais autorizados. A homologação operacional integral continua dependente das fontes e evidências da implantação.

Implementação da Sprint 04: contratos de certificado e senha, leitura de planilha protegida com senha conhecida, worker NFePHP separado e versionado, seleção gráfica de A1, consulta de lotes NF-e autorizados, fila persistente por CNPJ/NSU, gestão e exportação de documentos. A disponibilidade real depende de certificado, elegibilidade, rede e serviço da implantação. Não inclui CT-e/NFS-e, emissão, manifestação ou comprovação de completude mensal. Veja [aquisição fiscal](FISCAL.md).

| ID | Critério | Situação da primeira entrega |
| --- | --- | --- |
| A01 | Core sem fornecedores privados | Fundação executável; teste e instalação isolada |
| A02 | Instalação limpa sem perfil privado | Fundação isolada; verificação de fronteira |
| A03 | Troca de fonte sem alterar engine | Contratos e barreira inicial; conectores reais pendentes |
| A04 | Conector privado independente | Fronteira/licença definidas; instalação isolada pendente |
| A05 | Toda configuração operacional gráfica | Pendente S01; CLI atual é ferramenta técnica |
| A06 | Credenciais fora do código | Sem segredos incluídos; cofre real pendente S01 |
| A07 | Árvore pública sem dados de clientes | Verificação de fronteira e dados sintéticos |
| A08 | SharePoint/OneDrive como entrada | Planejado S03, sem suporte anunciado |
| A09 | SharePoint/OneDrive como saída | Planejado S03, sem suporte anunciado |
| A10 | Pacotes portáteis e auditáveis | Formato/verificador inicial; trilha operacional pendente |
| A11 | Recuperar históricos autorizados | Inspeção local inicial; descoberta/restauração pendentes |
| A12 | Falha remota preserva pacote local | Desacoplamento definido; fila/recuperação pendentes |
| A13 | Não anunciar integração não implementada | Aplicado a documentação e demonstração |
| A14 | Implantação inicial sem impor seus sistemas | Separação física e arquitetura; homologação privada pendente |

## Rastreabilidade da diretriz universal

Seções 1–4: idioma, arquitetura e modelos. 5–11: SDK, fronteiras, elegibilidade, ciclo de vida e estudo REST. 12–17: abstrações de repositório e plano Microsoft 365. 18–22: formato, manifesto, estrutura de saída, fila e histórico. 23–24: perfis externos e monorepositório público. 25–27: este roadmap, critérios A01–A14 e prioridade do núcleo/SDK. Implementação física e autenticação de cada conector continuam sujeitas a testes reais autorizados.
