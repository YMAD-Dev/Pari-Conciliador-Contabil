# Google Drive para computador

O Pari pode usar as pastas que o **Google Drive para computador** disponibiliza no Windows. A integração usa o acesso do usuário já conectado nesse aplicativo.

1. No Pari, abra **Integrações → Adicionar pasta**.
2. Escolha **Google Drive para computador** em **Tipo de armazenamento**.
3. Selecione **Entrada**, **Saída** ou **Entrada e saída** em **Uso da pasta**.
4. Clique em **Escolher pasta no computador** e selecione a pasta desejada na unidade do Google Drive.

Para entrada, navegue ou atualize o índice de metadados. A preparação exige uma empresa com atividade vigente e cria uma cópia privada, com hash e origem, sem alterar o original. Um vínculo entre pasta e empresa registra a organização pretendida; a identidade documental permanece sujeita à conferência.

Para saída, selecione um pacote com manifesto, confirme sua revisão e inicie a entrega. O Pari cria uma pasta nova e verifica os arquivos pelo sistema de arquivos. O recibo informa **cópia local verificada; sincronização com a nuvem ainda não confirmada**. O aplicativo do Google controla a sincronização remota.

Arquivos transmitidos sob demanda precisam estar acessíveis para leitura. A indisponibilidade da unidade, perda de rede ou alteração da versão bloqueia a tarefa e preserva o histórico. Documentos nativos representados apenas por atalhos, como `.gdoc` e `.gsheet`, precisam ser exportados para um formato suportado antes da preparação.

Na leitura pelo provedor **Google Drive para computador**, o caminho canônico aprovado e o volume montado identificam a raiz lógica. Uma mudança apenas no número interno da pasta é revalidada automaticamente, sem exigir novo cadastro. Cada operação continua fixando a identidade corrente e verificando caminho, links e versão dos arquivos. Mudança de volume ou desvio do caminho autorizado permanece bloqueado. A política dos provedores de pasta local e rede continua usando sua identidade física persistida.

Esta implementação não usa a API REST do Google Drive nem confirma o recebimento remoto de um arquivo. Veja a [documentação do Google Drive para computador](https://support.google.com/drive/answer/10838124?hl=pt-BR) para disponibilidade offline e sincronização.
