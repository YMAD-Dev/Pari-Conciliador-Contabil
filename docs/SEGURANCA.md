# Segurança e limites

Fronteiras de confiança: conectores/respostas externos; arquivos de pacote importados; contexto de empresa/organização; cofre; diretório público; dados operacionais privados. O Studio é um aplicativo desktop local, com host nativo e núcleo Python por stdio. A autenticação Microsoft usa o navegador e um retorno temporário em localhost. Não há execução de plugins de terceiros nem serviço multiusuário nesta versão.

Controles implementados: permissões declaradas antes do registro, descoberta de capacidades, tipos e versão de registros canônicos, empresa/organização/instância autorizadas, nomes e hashes de pacote, ausência de sobrescrita, limites de tamanho, rejeição de links e erros de conector sem respostas brutas. Nenhum `eval`, `exec`, shell ou import de entry point é usado para interpretar dados externos.

Conectores não confiáveis permanecem sem execução até existir sandbox efetivo do SO. A segurança de pacotes presume diretório local de saída protegido e sem gravação concorrente por principal hostil; o verificador não oferece resistência completa a TOCTOU contra atacante que possa mudar o disco durante a leitura. Pacotes obtidos externamente devem ser copiados para área privada de inspeção e não executados. Integridade SHA-256 não é assinatura de autoria.

Os gates de demonstração são sintéticos. Não homologam regras tributárias, folha, elegibilidade fiscal real nem escrituração. A verificação do schema fiscal de cada país, políticas de autorização/RBAC e revisão de evidência documental pertencem às etapas posteriores.

O Studio implementa cofre do SO, broker restrito, permissões por instância, interface isolada, revogação e auditoria local. Assinatura de executáveis, isolamento efetivo para plugins externos, controle multiusuário e restauração operacional continuam nas etapas correspondentes do roadmap. Não há fallback em texto puro.

O `.gitignore` evita inclusão acidental de classes comuns de segredos, mas não impede inclusão forçada nem equivale a controle de CI. Antes de distribuir, executar validação de fronteira pública, testes, revisão de segurança e inventário/licenças. A instalação limpa foi tratada como verificação da fundação, sem anunciar homologação do produto integral.

## Sprint 01 — Studio desktop

O renderer do Electron usa `contextIsolation`, sandbox e Node desativado. O preload só permite operações nomeadas; o processo principal valida a janela/origem e faz RPC sequencial por stdio. O engine empacotado é iniciado por caminho fixo com `shell: false`. Navegação, pop-ups, permissões e conexões de rede do renderer são negados. A CSP não permite scripts inline; estilos inline ficam permitidos para o pipeline CSS do Vite em desenvolvimento, e o build de produção extrai o CSS para arquivo local.

O banco SQLite, cache, preferências e cofre residem no perfil local do Windows (`%LOCALAPPDATA%\\Pari\\Studio`), fora do repositório e de pastas sincronizadas. `safeStorage` cifra o valor no Windows/macOS; sem disponibilidade do recurso, a operação falha sem fallback em texto simples. A interface recebe só rótulo, referência e estado. A exportação de perfil usa campos permitidos explicitamente, sem conteúdo ou referência do cofre. Revogação remove o ciphertext ativo e remoção da instância revoga seus registros vinculados.

A suíte portátil iniciou a aplicação com `PATH` limitado ao Windows, sem Node/Python, persistiu onboarding e conexão através de reinício, conferiu que um segredo de teste não aparece em texto claro no arquivo, e verificou revogação/ciphertext removido. Isso valida os fluxos locais dessa build, sem substituir auditoria independente, análise dinâmica de ameaças, assinatura do binário ou teste de penetração. Esta entrega não executa conectores de terceiros e não foi assinada para distribuição pública.

## Repositórios e Microsoft 365

O cadastro de pasta local passa pelo diálogo nativo. O renderer não registra caminhos diretamente nem executa workers por RPC. Raízes e arquivos são verificados; links, inclusive hard links na leitura de arquivos, não atravessam o limite da pasta escolhida. O armazenamento interno do Pari e seus ancestrais não podem ser cadastrados como fontes. Conteúdo com marcadores comuns de credenciais é bloqueado, sem promessa de classificação completa de dados sensíveis.

Preparar conteúdo exige atividade vigente da empresa no backend, antes e depois da leitura. Vínculos de pastas não confirmam identidade documental. O índice consulta metadados e mantém o último resultado completo quando uma atualização falha. Cursores delta ficam presos ao recurso autorizado; a indisponibilidade de delta não amplia o acesso ao drive inteiro.

O host Microsoft usa MSAL Node, PKCE e cache protegido pelo Cofre. Tokens e URLs de upload permanecem fora do renderer, do Python e dos perfis exportados. Escritas concorrentes do Cofre são serializadas; uma alteração que ultrapasse seu limite é recusada antes de substituir o arquivo utilizável.

Entregas exigem pacote íntegro e revisão explícita, criam pastas novas e são verificadas por releitura. As filas persistem estado e checkpoints. Uma interrupção pode deixar um resultado parcial no destino; a retomada usa a mesma identidade de entrega e confere os bytes existentes. Não há remoção automática de documentos remotos.
