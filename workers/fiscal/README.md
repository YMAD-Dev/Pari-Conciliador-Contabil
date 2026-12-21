# Worker fiscal do Pari — protocolo 1

Processo PHP separado, uma chamada JSON por stdin e uma resposta JSON por stdout. Sem shell, argumentos com segredos ou logs de envelopes. Operações internas: health, inspect, prepare (sem rede) e distribute. Somente o broker nativo envia material A1/senha, em memória, e a distribuição é iniciada por tarefa persistida e autorizada no núcleo.

`composer install --no-dev --prefer-dist --no-plugins --no-scripts` instala as versões de `composer.lock`. Veja [o guia fiscal](../../docs/FISCAL.md) para preparar o runtime. `vendor` e os binários PHP não são versionados. O empacotamento preserva as fontes, licenças e avisos das dependências instaladas.

O código original do worker é Apache-2.0. NFePHP/sped-nfe 5.2.14 e sped-common 5.1.19 oferecem licença MIT entre as alternativas declaradas; esta integração utiliza essa alternativa e preserva os avisos originais. O arquivo `composer.lock` registra as licenças de todas as transitivas. PHP mantém sua licença própria, incluída no runtime oficial. O bundle de autoridades certificadoras vem de curl.se e preserva seus avisos.
