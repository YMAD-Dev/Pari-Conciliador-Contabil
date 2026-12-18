# Segurança e limites da fundação

Fronteiras de confiança: conectores/respostas externos; arquivos de pacote importados; contexto de empresa/organização; cofre; diretório público candidato; dados operacionais privados. A versão atual é uma biblioteca/CLI local de desenvolvimento, sem servidor HTTP, autenticação de usuários ou plugin executável.

Controles implementados: permissões declaradas antes do registro, descoberta de capacidades, tipos e versão de registros canônicos, empresa/organização/instância autorizadas, nomes e hashes de pacote, ausência de sobrescrita, limites de tamanho, rejeição de links e erros de conector sem respostas brutas. Nenhum `eval`, `exec`, shell ou import de entry point é usado para interpretar dados externos.

Conectores não confiáveis permanecem sem execução até existir sandbox efetivo do SO. A segurança de pacotes presume diretório local de saída protegido e sem gravação concorrente por principal hostil; o verificador não oferece resistência completa a TOCTOU contra atacante que possa mudar o disco durante a leitura. Pacotes obtidos externamente devem ser copiados para área privada de inspeção e não executados. Integridade SHA-256 não é assinatura de autoria.

Os gates de demonstração são sintéticos. Não homologam regras tributárias, folha, elegibilidade fiscal real nem escrituração. A verificação do schema fiscal de cada país, políticas de autorização/RBAC e revisão de evidência documental pertencem às etapas posteriores.

Próximos controles obrigatórios: cofre do SO, broker restrito, interface segura, API autenticada local com autorização por objeto, grants por instância, sandbox e rede restrita, assinatura/pinning de conectores, revogação, auditoria persistente, isolamento de cache e restauração autorizada. Não há fallback em texto puro.

O `.gitignore` evita inclusão acidental de classes comuns de segredos, mas não impede inclusão forçada nem equivale a controle de CI. Antes de distribuir, executar validação de fronteira pública, testes, revisão de segurança e inventário/licenças. A instalação limpa foi tratada como verificação da fundação, sem anunciar homologação do produto integral.

## Sprint 01 — Studio desktop

O renderer do Electron usa `contextIsolation`, sandbox e Node desativado. O preload só permite operações nomeadas; o processo principal valida a janela/origem e faz RPC sequencial por stdio. O engine empacotado é iniciado por caminho fixo com `shell: false`. Navegação, pop-ups, permissões e conexões de rede do renderer são negados. A CSP não permite scripts inline; estilos inline ficam permitidos para o pipeline CSS do Vite em desenvolvimento, e o build de produção extrai o CSS para arquivo local.

O banco SQLite, cache, preferências e cofre residem no perfil local do Windows (`%LOCALAPPDATA%\\Pari\\Studio`), fora do repositório e de pastas sincronizadas. `safeStorage` cifra o valor no Windows/macOS; sem disponibilidade do recurso, a operação falha sem fallback em texto simples. A interface recebe só rótulo, referência e estado. A exportação de perfil usa campos permitidos explicitamente, sem conteúdo ou referência do cofre. Revogação remove o ciphertext ativo e remoção da instância revoga seus registros vinculados.

A suíte portátil iniciou a aplicação com `PATH` limitado ao Windows, sem Node/Python, persistiu onboarding e conexão através de reinício, conferiu que um segredo de teste não aparece em texto claro no arquivo, e verificou revogação/ciphertext removido. Isso valida os fluxos locais dessa build, sem substituir auditoria independente, análise dinâmica de ameaças, assinatura do binário ou teste de penetração. Esta entrega não executa conectores de terceiros e não foi assinada para distribuição pública.
