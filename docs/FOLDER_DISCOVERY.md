# Localização automática das pastas da empresa

Ao conciliar uma empresa, o Pari pesquisa as fontes de entrada configuradas que ainda não possuem um vínculo de pasta. Você acompanha a busca no próprio fluxo; outras fontes continuam trabalhando.

![Escolha contextual entre pastas; dados inteiramente sintéticos](images/folder-discovery.png)

- **Uma opção compatível:** vincula a pasta automaticamente e inicia a coleta. O nome serve para localizar a pasta; a identidade e a cobertura dos documentos continuam sujeitas à validação da engine.
- **Mais de uma opção:** apresenta nome, localização e os motivos encontrados. Selecione uma ou mais pastas e clique em **Usar pastas selecionadas**.
- **Nenhuma opção:** pergunta se a empresa realmente não possui pasta naquela fonte. A ausência só é registrada depois de marcar a confirmação e clicar em **Confirmar ausência nesta fonte**. Também é possível indicar uma pasta em Documentos.
- **Busca incompleta:** informa problemas de acesso ou limites. Não transforma uma fonte inacessível em ausência confirmada. Você pode conferir opções disponíveis ou pesquisar novamente após resolver o acesso.

O botão de **confirmações** na barra do fluxo abre as etapas que precisam de resposta. As escolhas aguardam o checkpoint atual antes de serem aplicadas; uma execução pausada continua pausada. Ao resolver a localização, os resultados dependentes são revalidados e a coleta prossegue automaticamente.

## Como a busca funciona

Compara os nomes após normalizar acentos, maiúsculas, pontuação, prefixos numéricos e sufixos societários. Considera abreviações por palavras distintivas em comum e pequenas diferenças de grafia. CNPJ no nome de pasta ou arquivo e documentos de identificação ajudam a localizar opções mesmo quando a pasta possui um código genérico.

A busca prioriza o nível de empresa mais próximo da raiz autorizada e confere todas as páginas desse nível antes de escolher. Se encontra uma única pasta compatível ali, vincula e inicia a coleta sem continuar percorrendo o acervo das demais empresas. Se encontra alternativas naquele nível, pede a escolha. Só amplia a pesquisa quando o nível consultado não resolve a localização. O diretório contábil conhecido também ajuda a reconhecer e deixar de percorrer pastas de outras empresas.

Depois do vínculo, a coleta usa os anos que já foram informados na solicitação. Pastas anuais reconhecíveis de outros exercícios ficam fora da fila; não é necessário indicar manualmente cada ano ou arquivo. Documentos sem organização anual reconhecível continuam sendo conferidos pela identidade e pelas datas de seu conteúdo.

A leitura de conteúdo é delimitada: documentos com nomes de cadastro/CNPJ/contrato social e alguns arquivos da pasta candidata, nos formatos PDF, XML, TXT, JSON ou CSV. O documento original não é alterado. Encontrar um CNPJ em um documento é indício de localização, sem aprovação de titularidade contábil, assinatura ou fechamento.

A pesquisa usa os adaptadores existentes de pastas locais/rede, Google Drive para computador e Microsoft 365, dentro da raiz autorizada de cada fonte. Não varre o computador inteiro e não amplia a autorização do serviço. Uma pasta já vinculada a outra empresa é sinalizada e não é reassociada automaticamente. A raiz compartilhada de uma fonte também exige confirmação quando a evidência encontra um arquivo diretamente nela.

## Persistência e limites

Vínculos positivos ficam salvos na configuração da empresa. Confirmações de ausência são guardadas por empresa e fonte durante sete dias; **Pesquisar novamente** permite revisá-las antes desse prazo. Configurações ou identidade diferentes não reutilizam a decisão. Ausência de pasta confirmada pelo usuário continua sendo uma pendência documental, sem presumir ausência de movimento.

O coordenador salva progresso por página e documento. Limites atuais: até oito níveis de subpastas, mil páginas de diretório, dez mil pastas vistas, trinta candidatas e quinhentos documentos de identificação por busca. Cada documento de apoio tem até 2 MiB; em PDF são examinadas até três páginas, com limite de cem páginas no arquivo. OCR não faz parte desta descoberta. A leitura de documentos é uma amostragem limitada; ela não comprova que todo o conteúdo foi examinado. Limites da varredura de diretórios, interrupções ou erros mantêm a busca explicitamente parcial.

Pastas candidatas não são percorridas recursivamente durante a descoberta; a coleta normal percorre seu conteúdo depois do vínculo. Isso evita pesquisar repetidamente o mesmo acervo. A comparação por nome é uma heurística de localização e pode exigir correção pelo usuário; a conferência dos documentos permanece separada.

## Verificação

`npm run test:discovery -- <release>` executa o aplicativo portátil com dados sintéticos: uma pasta compatível após a primeira página, 120 árvores de outras empresas que não devem atrasar a resolução, exclusão de pastas anuais fora do pedido, duas opções exigindo seleção, confirmação explícita de ausência, coleta após escolha, decisões preservadas após reabrir e resultado financeiro pendente quando faltam saldos ou cobertura.
