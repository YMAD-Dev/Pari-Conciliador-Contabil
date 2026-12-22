# Navegação compartilhada

As sete telas do Studio usam `NavigationMenu`: uma cápsula flutuante com indicação da página atual, expansão pelo ícone e recolhimento ao rolar para baixo. Ao voltar mais de oitenta pixels, o menu se expande em telas maiores se tiver sido recolhido automaticamente. Recolher pelo botão ou por Escape prevalece sobre eventos de rolagem posteriores, até a próxima abertura explícita ou troca de tela. O foco dentro do menu impede o recolhimento automático durante o uso por teclado.

Em telas de até 800 pixels, a cápsula inicia recolhida e abre uma lista de destinos. Escolher uma tela recolhe a lista e leva o foco ao conteúdo. Escape recolhe o menu e devolve o foco ao botão de abertura. Os destinos ocultos ficam fora da ordem de tabulação. A preferência de movimento reduzido remove animações e transições.

A referência visual local `navigation_menu.md` foi adaptada para React, TypeScript, CSS e ícones já presentes no projeto, sem novas dependências. O menu substitui a navegação lateral e a entrada separada da automação. Os controles da conciliação continuam no canvas, abaixo da navegação global. A configuração inicial e os diálogos preservam seus próprios passos e ações; não são destinos adicionais de navegação.
