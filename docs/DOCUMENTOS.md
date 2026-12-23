# Pastas e preparação de documentos

No aplicativo desktop, abra **Integrações → Adicionar pasta → Escolher pasta no computador**. Informe um nome e selecione uma pasta local ou de rede no diálogo do Windows. O Pari usa as permissões do usuário conectado; não é necessário cadastrar senha de rede no aplicativo.

Em Documentos, selecione a pasta cadastrada para ver os arquivos. A navegação mostra nomes e tamanhos, com paginação, sem ler o conteúdo. Use **Atualizar índice de pastas** para consultar metadados também nas subpastas, com checkpoints e busca no índice. A interpretação de PDFs, XMLs ou planilhas pertence às etapas seguintes do projeto.

Para preparar um arquivo:

1. Escolha a fonte contábil e uma empresa com atividade confirmada e vigente. Se necessário, clique em **Atualizar atividade das empresas**.
2. Clique em **Preparar** ao lado do documento. Isso registra a tarefa na fila local.
3. Clique em **Executar preparação**. Um processo separado copia o arquivo para o armazenamento privado do Pari e verifica seu hash.
4. Acompanhe as abas **Fila** e **Preparados** na mesma seção. Cada página exibe até dez itens, usando totais calculados no banco, sem o limite antigo de cem registros para os contadores. Arquivos idênticos da mesma empresa compartilham um documento preparado, preservando as diferentes origens.

Os originais permanecem nas pastas. A empresa selecionada indica o escopo pretendido: não comprova que o arquivo pertence à empresa nem confirma sua competência. O estado **Aguardando conferência** exige validação posterior antes de qualquer uso contábil.

## Falhas e retomada

Tarefas e origens ficam no SQLite local. A preparação exige atividade vigente novamente no backend, inclusive no processo separado. Uma confirmação vencida bloqueia a leitura até ser atualizada, sem consumir uma tentativa. Falhas recuperáveis admitem até três tentativas. Uma tarefa interrompida pode ser retomada depois que seu prazo de execução expirar.

Se o arquivo mudar, atualize a pasta e prepare a nova versão. Se a identidade da pasta mudar, selecione-a novamente; o histórico anterior permanece registrado. O Pari não substitui silenciosamente arquivos da fonte ou cópias locais com hash divergente.

## Limites da implementação

- Até 100 itens por página, 20 mil entradas por diretório e 64 MiB por documento. Não há execução de documentos, macros ou programas.
- Links, caminhos que escapem da pasta, nomes reservados e formatos de certificados/programas são bloqueados. Marcadores comuns de credenciais também impedem a preparação; isso não constitui classificação completa de conteúdo sensível.
- O estado da versão na pasta usa tamanho e data de modificação. O hash do conteúdo é calculado depois da leitura e não equivale a assinatura ou autenticação do fornecedor.
- Os caminhos dos repositórios permanecem na configuração privada deste computador. Não integram o perfil público de conectores exportado pelo aplicativo.
- O botão **Documentos → Entregas** abre sob demanda o painel de entrega, que importa o `manifest.json`, confere o inventário, exige revisão explícita e mantém fila e recibo. O identificador de empresa no manifesto deve corresponder ao código selecionado na fonte. Arquivos aguardando conferência não são promovidos automaticamente a pacotes aprovados.
- Configure o uso de cada pasta como entrada, saída ou ambos. A repetição de uma entrega verifica o resultado existente; conteúdo diferente ou um destino incompatível é recusado.
- [Google Drive para computador](GOOGLE_DRIVE.md) usa a pasta montada. [OneDrive e SharePoint pela API](MICROSOFT_365.md) usam autenticação própria e configuração privada.

## Verificação para desenvolvimento

```powershell
python -m unittest discover -s tests -v
python -m compileall -q pari_core pari_models pari_sdk
python -m pari_core demo
cd apps/studio
npm run test:host
npm run test:desktop
npm run package:desktop
npm run test:repositories -- <pasta-da-versao-portatil>
```

O último teste usa somente uma base e documentos sintéticos temporários. Exercita a seleção nativa, as permissões da interface e a preparação no executável empacotado, com o Python retirado do `PATH` do aplicativo.

Os indicadores Na fila X/Y e Preparados Z/Y contam solicitações de preparação, com Y igual ao total do escopo selecionado. Erros permanecem pendentes e não contam como preparados. A aba Preparados lista documentos únicos: arquivos idênticos podem compartilhar uma cópia. A barra representa solicitações concluídas, sem declarar cobertura ou validação contábil.

Pastas e contas Microsoft 365 são administradas em Integrações. Fontes desabilitadas ficam fora da lista principal, preservando configuração e histórico. Conectores desabilitados continuam acessíveis pelo botão Desabilitadas, para reativação ou remoção explícita.
