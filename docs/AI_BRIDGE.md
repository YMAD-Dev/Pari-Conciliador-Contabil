# Assistente, AI Bridge e MCP

O Assistente transforma pedidos em propostas revisáveis e usa o mesmo
`ReconciliationRequest` e coordenador da tela Conciliações. Conversas e propostas
ficam no banco local do espaço; cada execução está ligada à empresa, fonte e anos
aprovados. A proposta, sozinha, não inicia execução.

## Usar no Pari

1. Abra **Assistente** e escreva: “Concilie a Empresa Exemplo de 2024 e 2025”.
   Também aceita intervalos como “2023 a 2025”.
2. Se faltar empresa ou período, responda na mesma conversa.
3. Escolha a empresa/fonte quando houver nomes ou códigos repetidos.
4. Revise os anos e escolha a decisão da consulta à SEFAZ e o modo simultâneo
   ou em fila. Clique em **Iniciar conciliação**.
5. Acompanhe as etapas no chat ou clique em **Abrir fluxo**. **Cancelar execução**
   impede novas etapas; trabalho em andamento pode salvar seu checkpoint.

O modo **Local · comandos de conciliação** é um interpretador de comandos, sem
modelo generativo. Aceita pedidos como “Quero conciliar…”, “Concilie…” e “Faça a
conciliação bancária…”. Não é um assistente de perguntas gerais. Funciona sem chave
ou envio externo e usa o cadastro disponível para resolver a empresa.

Conversas são reabertas após fechar o aplicativo. Limites: 1.000 sessões por
espaço, 100 mensagens por sessão e 2.000 caracteres por pedido; a lista mostra as
100 sessões mais recentes. Propostas expiram em quinze minutos. Envie novamente
o pedido para renová-las. Padrões reconhecíveis de senha, token ou chave são
recusados; use o Cofre para credenciais.

## Proposta tipada

Entrada de `LocalApplication.dispatch('ai.prepare', payload)`:

```json
{"company_query":"Empresa sintética","years":[2025]}
```

`source_instance_id` é opcional para restringir a busca a uma fonte contábil
habilitada. Empresa pode ser pesquisada por palavras do nome, código exato ou
CNPJ completo. A busca ignora acentos e diferenças de caixa; não aplica escolha
silenciosa por similaridade. Códigos repetidos entre fontes permanecem ambíguos.

| Estado | Próxima ação |
| --- | --- |
| `not_found` | Corrigir o nome/código ou atualizar o cadastro |
| `needs_refinement` | Restringir a pesquisa; retorno limitado a vinte candidatas |
| `needs_selection` | Escolher explicitamente a empresa e a fonte |
| `needs_activity` | Atualizar a confirmação de atividade |
| `ready` | Apresentar a proposta; solicitar a decisão fiscal no fluxo autorizado |

As operações de sessão são `ai.session.create`, `ai.snapshot`, `ai.message`,
`ai.approve` e `ai.cancel`. A revisão esperada é obrigatória para alterações. A
aprovação liga sessão e workflow na mesma transação; repetição da mesma aprovação
reutiliza o workflow. Escopo diferente, proposta expirada, identidade alterada ou
atividade revogada impedem a aprovação. `ai.prepare` não concede autorização:
`execution_started` permanece falso e `fiscal_authorization_required`, verdadeiro.

## Interpretação opcional pela OpenAI

Em **Configurar assistente**, escolha **OpenAI**, informe um modelo disponível na
sua conta API e a chave e autorize o envio. A chave fica no Cofre do sistema
operacional; a configuração armazena sua referência. A troca da chave revoga a
referência anterior; revogação durante um pedido descarta sua resposta.

O host envia somente o pedido e o contexto estruturado de empresa/anos à origem
fixa `https://api.openai.com/v1/responses`, com `store: false`. Não envia o histórico
completo, cadastro de empresas, documentos, SQL ou credenciais como contexto. O uso
pode gerar cobrança na conta API. Disponibilidade e políticas de retenção dependem
do provedor. Não há configuração de endpoint arbitrário.

A resposta usa JSON Schema estrito e passa novamente pela validação de domínio.
O modelo não autoriza nem executa operações. Recusas, resposta incompleta, excesso
de tamanho, erro ou cancelamento preservam a proposta anterior. **Cancelar
interpretação** interrompe o pedido ao provedor; depois da aprovação, use
**Cancelar execução**. Conteúdo de raciocínio não é exibido nem persistido. Os
caminhos internos de contexto/resultado são privados do host, fora do preload.

O contrato HTTP, Cofre, erros, limites e cancelamento são testados com transporte
sintético. Uma conta API real exige sua chave/modelo; a homologação local não
representa uma chamada paga ao provedor externo.

## Cliente MCP

Em **Configurar assistente → Conectar outra IA por MCP → Mostrar configuração
MCP**, copie o JSON para o cliente MCP deste computador. O comando usa o engine
empacotado e o perfil local. Depois de mover o aplicativo, obtenha uma configuração
atualizada. Em desenvolvimento:

```text
python -m pari_core.studio_bridge --data-dir <perfil-local>/Database --mcp
```

O transporte é stdio: o usuário autoriza o cliente a iniciar o processo local.
Não abre porta HTTP nem recebe conexões remotas. O servidor negocia o ciclo de
inicialização MCP e expõe três ferramentas:

| Ferramenta | Entrada | Efeito |
| --- | --- | --- |
| `pari_propose_reconciliation` | `company_query`, `years` | Proposta para revisão no desktop |
| `pari_session_status` | `id` | Proposta e atividade da própria conexão |
| `pari_cancel_session` | `id`, `revision` | Cancela a própria proposta/execução |

Uma conexão MCP só acessa as sessões que criou nessa execução do servidor. Não
recebe o histórico global nem possui ferramenta de aprovação. Propostas aparecem
no Assistente e aguardam revisão e decisão fiscal no desktop. Ao reiniciar o
servidor, a conversa continua no Pari; o novo cliente não herda a autorização da
conexão encerrada. Campos extras, shell e caminhos arbitrários são rejeitados.

## Atividade e validação

O host acompanha eventos numerados do coordenador a cada segundo e envia um
fluxo incremental pelo IPC nativo para a conversa selecionada. A assinatura é
encerrada ao sair da conversa. As consultas de sessão a cada 1,5 segundo mantêm a
lista de conversas e o histórico sincronizados. O anúncio acessível não repete o
mesmo evento. Não há streaming de tokens ou raciocínio do modelo. O histórico
mostrado é limitado aos últimos cinquenta eventos públicos; checkpoints e erros
brutos de provedores não são expostos.

Testes do pacote cobrem pedido, esclarecimento, aprovação, execução/cancelamento,
reabertura, acessibilidade desktop/celular e interoperabilidade com o SDK MCP.
O modo local usa dados sintéticos isolados na homologação. Isso não atesta a
completude documental de uma empresa real.

Referências: [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[ciclo MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
e [ferramentas MCP](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).
