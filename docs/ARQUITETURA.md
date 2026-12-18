# Arquitetura universal — decisão ADR 001

Estado: implementada nas fronteiras iniciais da Sprint 00; demais componentes planejados. Versão de contratos 1.0.0; aplicação 0.1.0.dev0.

O monorepositório público inicial contém três pacotes Python separáveis: `pari_models`, `pari_sdk` e `pari_core`. Os contratos ficam disponíveis para desenvolvimento independente de conectores. A distribuição independente do SDK em artefato próprio será concluída antes de publicar um catálogo. O core depende de modelos e contratos; nunca de implementações privadas. A organização por pacotes reais substitui diretórios vazios que sugeririam módulos já implementados.

```mermaid
flowchart LR
  UI[Studio / interface futura] --> C[Core universal]
  C --> M[Modelos canônicos]
  C --> S[SDK e contratos]
  P[Conectores públicos opcionais] --> S
  V[Conectores privados externos] --> S
  C --> F[Pacote portátil local]
  F --> Q[Fila de entrega futura]
  Q --> R[Contrato de saída]
  R --> D[Repositório autorizado]
```

Camadas: aplicação pública; SDK público; conectores públicos opcionais; conectores privados distribuídos separadamente; perfil local de implantação; dados e credenciais privados. As últimas três camadas ficam fora da árvore pública e não participam da compilação do core.

## Modelo canônico

Organização e empresa delimitam toda entidade operacional. A empresa possui identidade fiscal com país, esquema, valor normalizado e indicador de verificação. O conector é responsável por validar o esquema fiscal aplicável e jamais declarar verificação apenas por remover pontuação. A preservação do identificador externo ocorre em `Provenance.external_id`; não se confunde com o ID interno do core.

O catálogo executável está em `pari_models/accounting.py` e no schema gerado. Inclui organização, empresa, identidade fiscal, elegibilidade, conta, plano, lançamento e componente, balancete, razão, conta e evento bancários, título, pagamento, baixa, provisão, documento fiscal e item, tributo, retenção, folha, fonte, evidência, conciliação, validação, execução e pacote. `Money` representa centavos inteiros e moeda, sem `float`. Ausência de saldo é `None`, nunca zero presumido. Data bancária, contábil e competência são distintas. Datas de rastreio exigem fuso.

`Entity` exige organização, empresa e proveniência. Organização, identidade, componentes e resultados são objetos de valor ou entidades raiz com escopo herdado. A barreira do SDK valida tipos recursivamente e rejeita empresa, organização ou instância fora do contexto autorizado. O schema é descritivo e não substitui verificações semânticas em Python. Campos de domínio adicionais e migrations terão novas versões compatíveis ou major quando houver ruptura.

Elegibilidade externa é uma interseção por identidade fiscal verificada e provedor configurado. Ausência, inatividade, situação desconhecida, ambiguidade e validade vencida bloqueiam novas execuções. O filtro não apaga históricos. Sem provedor externo, o perfil deverá escolher explicitamente uma estratégia autorizada; não há fallback automático para ativo.

## Configuração e credenciais — ADR 002

Perfil versionado externo ao código seleciona fontes, elegibilidade, repositórios, regras e instâncias. A interface gráfica será a única forma de configuração operacional; CLI desta entrega serve a desenvolvimento e inspeção. Exportar perfil exige lista positiva de campos, remoção de referências locais e credenciais, e revisão de permissões ao importar. Esse importador ainda não foi implementado.

Cofre do sistema operacional por usuário/serviço, com referências opacas e concessões por instância/operação. O core e a IA não recebem valores de segredos. O broker futuro entrega credenciais somente ao worker autorizado por canal dedicado e com revogação. O SDK define referências e autorização; persistência criptográfica e interface segura são critérios da S01. Não existe fallback de senha em texto puro.

Separar banco operacional, temporários, cache, cofre, pacotes validados e fila de saída. Banco local ativo não reside em OneDrive/SharePoint nem em pasta de sincronização. Política de retenção e backup são independentes do formato de pacote.

## Repositórios — ADR 003

`DocumentRepositoryConnector` oferece navegação paginada e download com ETag esperado. `RepositoryPage` transporta cursor incremental/delta quando suportado. `OutputRepositoryConnector` recebe pacote pronto, chave idempotente e versão esperada; retorna recurso, versão, hash e estado de verificação. Entrada e saída são capacidades independentes; várias instâncias podem coexistir. Um pacote não depende do banco original para inspeção.

Local, SMB, objetos, WebDAV, SFTP e serviços de documentos são implementações futuras opcionais, sem acesso implícito a todo o disco/rede. Indexação recursiva, paginação, limites, versões, deduplicação e origem serão testados por conector. Escrita requer política de conflito; sobrescrita silenciosa e exclusão automática são proibidas.

## Integridade e entrega — ADR 004

Primeiro validar os gates obrigatórios; depois gerar artefatos, manifesto, verificar localmente e enfileirar destinos. A fila futura terá chave estável pacote/revisão/destino, persistência transacional, tentativas, backoff, última falha sanitizada e recibo remoto. `pending`, `uploading`, `verifying`, `completed` e `failed` serão estados distintos por destino. `completed` exige conferência remota. Falha remota mantém pacote local imutável. A fila ainda não está implementada.

Mudanças de regras/fontes invalidam aprovações dependentes. O hash comprova integridade relativa ao manifesto, sem provar autoria ou veracidade contábil. Assinatura e confiança de origem são uma camada adicional futura.
