# AI Bridge — início da Sprint 07

O primeiro componente implementado prepara uma proposta de conciliação a partir
de campos estruturados. `LocalApplication.dispatch('ai.prepare', payload)` usa o
cadastro local e produz o mesmo `ReconciliationRequest` da engine e do workflow.
Esta etapa ainda não conecta um modelo, não oferece chat e não inicia execução.

Entrada:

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

Proposta não concede autorização. `execution_started` permanece falso e
`fiscal_authorization_required` permanece verdadeiro. Campos extras, incluindo
comandos, endpoints e supostos consentimentos do modelo, são rejeitados. Não há
shell, chamada externa, acesso ao Cofre ou gravação de proposta nessa etapa. O
payload integral não é salvo em logs. A operação ainda não está exposta pelo
preload/host desktop, até a implementação do consumidor e suas aprovações.

Próximas entregas da S07: sessões próprias e persistência delimitada; adaptador de
linguagem natural; chat; ferramentas tipadas/MCP com aprovações; transmissão de
eventos públicos e cancelamento; validação nativa do pedido até o mesmo workflow.
O modelo deve usar descrições de atividade públicas, sem expor raciocínio privado.
