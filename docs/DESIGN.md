# Identidade visual Pari

A ficha da coruja fornecida pelo responsável define a direção visual: azul-marinho, azul vivo, verde-água, cinza claro e branco. A paleta foi adaptada visualmente para a interface; o desenho original do mascote não é redistribuído neste repositório.

`apps/studio/src/brand-theme.css` aplica os tokens compartilhados sobre os componentes existentes. `design-tokens.json` documenta os valores e `design-preview.html` oferece uma demonstração local e independente, sem dependências ou acesso à rede.

## Cores e estados

| Uso | Cor |
| --- | --- |
| Fundo geral e canvas | `#081426` |
| Cards, formulários e painéis | `#112449` |
| Superfície elevada | `#18335B` |
| Campos e app bar | `#0C1D38` |
| Ação principal | `#0061F2` |
| Texto principal | `#F6F6FA` |
| Texto secundário | `#C3CDE0` |
| Links, foco e pontos do fluxo | `#8CC4FF` |
| Estado positivo | `#59E2CA` |
| Confirmação ou alerta | `#FFDB8B` |
| Erro | `#FFB7C5` |

Os tons de alerta e erro preservam o significado dos estados. As logos das integrações mantêm suas cores originais.

## Layout e interação

Os painéis compartilham bordas, tipografia Jakarta, espaçamento de 16–24 px e cantos de 12 px; campos e botões usam 8 px. O catálogo mantém cards compactos. Formulários preservam agrupamentos e rodapé de ações; detalhes de integrações continuam no drawer. A navegação compartilhada recolhe e expande em todas as telas.

Conciliações ocupa a área de trabalho e apresenta as etapas nos balões. No modo simultâneo, o início se ramifica para cada fonte, sem conectar uma fonte à seguinte. No modo individual, as fontes seguem encadeadas. Os pontos se deslocam nas ligações com atividade real, incluindo o intervalo entre lotes. Pausa, término da atividade e preferência por movimento reduzido interrompem os pulsos, preservando as linhas e os estados visíveis.

## Verificação

Os pares principais de texto e fundo têm contraste calculado de pelo menos 4,5:1. A suíte de interface verifica contraste com axe, navegação por teclado, formulários, detalhes, notificações e as sete telas. O fluxo verifica deslocamento dos pontos, ramificações independentes, pausa e movimento reduzido. Alterações visuais não alteram autorização, decisões de confirmação, cobertura documental ou resultado contábil.
