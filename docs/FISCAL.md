# Aquisição fiscal

A área **Documentos fiscais** permite vincular um certificado A1 (.pfx/.p12) à identidade de uma empresa ativa, consultar o próximo lote de distribuição NF-e, acompanhar a fila e exportar cópias dos XMLs recebidos. A versão inicial não consulta CT-e ou NFS-e e não realiza emissão, cancelamento ou manifestação.

![Documentos fiscais no aplicativo portátil, com dados inteiramente sintéticos](images/pari-fiscal-desktop.png)

A captura foi feita no teste portátil com certificado e planilha sintéticos e resposta de distribuição substituída por fixture. Não representa uma consulta real de empresa.

## Configurar pelo aplicativo

1. Em Integrações, confirme o cadastro e a atividade da empresa pelo provedor da implantação.
2. Abra Documentos fiscais, selecione a fonte, a empresa ativa e o período usado para organizar os resultados.
3. Clique em Vincular certificado A1, informe a UF e a senha e escolha o arquivo. O CNPJ exato e a validade precisam corresponder à empresa. Certificados de procurador, e-CPF, A3 e certificados vencidos não são aceitos por este provedor.
4. Se a senha estiver em uma planilha, marque essa opção. Informe a senha conhecida de abertura, a aba e os nomes exatos dos cabeçalhos de CNPJ e senha na primeira linha. Em seguida, selecione certificado e planilha. A planilha permanece no local original; a senha de abertura não é salva.
5. Confirme a autorização para consultar a empresa e clique em Consultar próximo lote. O resultado aparece na fila; cada novo lote exige uma ação explícita. Use Exportar XML para salvar uma cópia com nome novo.

O CNPJ da planilha deve ser texto, com ou sem pontuação, e aparecer uma única vez. Fórmulas e macros não são aceitas como senhas. A leitura suporta XLSX aberto normalmente ou criptografado com a senha fornecida. Não há recuperação de senhas. Arquivos legados XLS devem ser convertidos pelo titular para XLSX com as permissões normais do Excel.

Uma cópia do PKCS12 continua cifrada com sua senha no armazenamento privado do aplicativo; a senha vai para o Cofre do sistema operacional, vinculada exclusivamente ao certificado. A interface recebe metadados e referências. Revogar ou substituir o vínculo encerra o uso do anterior e preserva o histórico.

## Cobertura e retomada

A distribuição opera por **NSU**, e não por intervalo mensal. O período selecionado filtra os documentos já recebidos; a disponibilidade depende da SEFAZ. Um resumo não equivale a XML completo. O fim do fluxo de NSUs não comprova completude do período, escrituração ou conciliação.

O cursor é único por CNPJ na instalação e só avança após validar e persistir o lote inteiro. Resumos, XMLs completos e eventos ficam separados, com origem, hash e estado de assinatura ainda não verificada. XMLs completos exigem vínculo explícito do CNPJ como emitente, destinatário, transportador ou autorizado em `autXML`. Os dois últimos permitem acesso, mas ficam classificados como **documentos de terceiros**, sem atribuição à contabilidade da empresa consultante. Resumos e eventos mantêm vínculo contábil a confirmar. Documentos inválidos ou sem esse vínculo interrompem o lote sem avançar a sequência. As datas ou valores não informados permanecem ausentes.

Se um lote já recebido ficou bloqueado durante a validação, **Reprocessar lote salvo** confere novamente seu hash, a atividade da empresa e o cursor original. A operação usa apenas o arquivo privado recebido: não consulta a SEFAZ, não antecipa a próxima consulta e não duplica documentos. Alteração do arquivo ou avanço posterior do cursor impede a retomada.

Retornos 137 (sem novos documentos), 656 (consumo indevido), fim do fluxo e falhas de resultado incerto aplicam espera conservadora de uma hora. Consultas interrompidas são identificadas após dois minutos, sem repetição automática. O responsável deve coordenar outros programas que também consultem o mesmo CNPJ: o Pari não conhece o cursor de outra instalação. Não altere cursores manualmente para contornar limites do serviço.

Se o retorno 656 informar uma sequência anterior de outro consumidor, o Pari oferece **Usar sequência informada pela SEFAZ**. Essa ação exige reconhecer a lacuna histórica, registra o intervalo não verificado e mantém a espera obrigatória. Não recupera nem valida documentos anteriores. A regra de sequência compartilhada e a espera constam da [Nota Técnica oficial do serviço de distribuição](https://www.nfe.fazenda.gov.br/pOrtal/exibirArquivo.aspx?AspxAutoDetectCookieSupport=1&conteudo=P0U3lU1Fe40%3D).

## Worker e instalação de desenvolvimento

O núcleo permanece executável sem o módulo fiscal. Para testar ou empacotar a aquisição fiscal no Windows x64:

```powershell
python -m pip install ".[fiscal]"
python tools/setup_fiscal_runtime.py
cd apps/studio
npm ci
npm run package:desktop
```

O preparador instala PHP isolado em `private-runtime`, verifica SHA-256 do download oficial, instala as versões do `composer.lock` sem plugins/scripts e prepara o bundle de CAs. Não modifica PATH. Para iniciar o Studio diretamente do código, defina `PARI_FISCAL_PHP` com o caminho absoluto de `private-runtime/php/php.exe`.

O pacote inclui PHP e o worker; a estação de destino não precisa de PHP, Composer, Python ou Node no PATH. O transporte aceita somente o endpoint HTTPS de distribuição em produção configurado no código, valida servidor/cadeia/nome, recusa redirecionamentos e usa as chaves somente em memória durante a consulta. O protocolo não oferece operações de emissão ou eventos fiscais.

As versões e hashes estão em `workers/fiscal/runtime-lock.json`; transitivas PHP em `composer.lock`. Atualizar esses arquivos exige revisar avisos de segurança, compatibilidade e repetir os testes. Downloads mudados falham com segurança; não desative a conferência de integridade.

## Verificação

Os testes Python cobrem escopo de credenciais, planilha cifrada com senha conhecida, XML hostil, identidade, valores em centavos, fila e cursores. Os testes nativos cobrem referências, substituição, revogação, hash e canais internos. O teste portátil `npm run test:fiscal -- <pasta-do-release>` usa certificado e planilha sintéticos, Cofre real e transporte de distribuição explicitamente substituído por fixture; ele não chama a SEFAZ. Uma homologação real precisa de certificado válido, empresa ativa, rede e autorização próprios da implantação.

Limites iniciais: até 50 documentos por lote, XML até 2 MiB, resposta intermediária até 12 MiB, planilha até 16 MiB, 10 mil linhas e 100 colunas. A interface navega em páginas de 200 documentos por CNPJ e período, com sequência estável, e apresenta as 100 consultas e lacunas mais recentes. Os registros anteriores permanecem no armazenamento privado.
