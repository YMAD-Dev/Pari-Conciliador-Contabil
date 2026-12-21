# Licenciamento e distribuição — ADR 005

## Engine contábil

Extração PDF usa pypdf 7.4.2 (BSD-3-Clause); o texto original da licença fica em `docs/third-party/pypdf-LICENSE.txt` e acompanha o pacote em `resources/third-party`. XLSX e XML usam as bibliotecas opcionais já documentadas. O OCR chama Windows.Media.Ocr, componente da instalação licenciada do Windows; não redistribui o sistema operacional nem usa serviço pago. A presença do idioma e a disponibilidade do componente são verificadas durante o uso. Referências: [pypdf no PyPI](https://pypi.org/project/pypdf/7.4.2/) e [OCR da Microsoft](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrengine).

## Módulo fiscal

O worker original usa Apache-2.0 e depende de NFePHP pelo protocolo de um processo separado. Para as bibliotecas NFePHP com licenciamento alternativo declarado, a distribuição adota MIT e preserva os textos originais em vendor. As transitivas e respectivas licenças constam do composer.lock. O runtime PHP inclui seus avisos e licença próprios. O pacote Python fiscal usa msoffcrypto-tool (MIT), openpyxl (MIT), defusedxml (PSF) e cryptography (Apache-2.0/BSD); seus avisos são mantidos no ambiente de distribuição. Consulte o guia fiscal para as versões e os testes exigidos.

Direção adotada para o código original desta fundação: Apache-2.0, com texto em `LICENSE`. A escolha atende à intenção de núcleo aberto e distribuição independente de conectores. Não determina a licença de código que terceiros ainda não forneceram, de contratos privados ou de assets externos.

A definição de obras derivadas da licença distingue obras separáveis e ligações a interfaces; direitos de uso e redistribuição continuam sujeitos às condições do texto. Por isso, manter SDK e protocolos públicos como fronteira clara favorece conectores distribuídos separadamente. Isso não dispensa verificar a licença de cada dependência e a autorização do titular de APIs/código privado. [Texto oficial Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0), [FAQ da fundação](https://www.apache.org/foundation/license-faq).

Conectores próprios podem adotar licenças compatíveis com sua distribuição. Antes de publicar: inventariar dependências transitivas, avisos/NOTICE, autoria, obrigações de atribuição, patentes e eventual copyleft. A escolha do core não transforma dependências copyleft em permissivas nem concede direitos sobre dados, marcas ou APIs.

Nenhum código, design system, mascote, implementação privada ou dependência de terceiros foi copiado para a árvore pública nesta entrega. O design autorizado será aplicado somente após conferência de proveniência e obrigações dos assets. Referências privadas e configurações de implantação ficam fora do repositório candidato.

Esta decisão técnica registra a avaliação inicial de compatibilidade, não um parecer jurídico sobre contratos futuros. Não houve publicação, commit nem transferência de propriedade nesta sessão. Fontes oficiais consultadas em 17/12/2026.
