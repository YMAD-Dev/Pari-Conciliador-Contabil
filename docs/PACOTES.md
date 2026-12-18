# Formato portátil de conciliação — 1.0.0

Um pacote é uma pasta autossuficiente de artefatos e `manifest.json`. Não exige o banco da estação de origem para verificar os arquivos. O formato é diferente do futuro backup completo da aplicação.

O manifesto contém versão do schema/aplicação, IDs do pacote/conciliação/empresa, competência, revisão, timestamps com fuso, inventário de fontes e arquivos, tamanho/hash SHA-256, validações, versões de regras/conectores/exportação, referências de auditoria e situação de entrega por destino.

Nesta fundação, o gerador recebe artefatos em memória e resultados de gates do chamador. Os quatro gates estruturais obrigatórios são `accounting`, `coverage`, `evidence` e `duplicates`, todos PASS e com IDs de evidência. Isso valida a estrutura da decisão; a autenticidade e suficiência da evidência dependem do motor futuro. A demonstração usa gates sintéticos. Os inventários `sources`, `connector_versions` e `audit_refs` permanecem vazios no exemplo; não representam coleta real nem trilha de produção. A versão inicial de regras é 1.0.0 e só descreve esse contrato estrutural. O formato será ampliado antes de uso operacional completo.

Exemplo de organização configurável a implementar na interface:

```text
Conciliacoes/Empresa/Exercicio/Competencia/Revisao/
  Fontes/
  Extratos/
  Fiscal/
  Dados/
  Conciliacao/
  ValidacaoEAuditoria/
  Excecoes/
  HistoricoDeExecucao/
  manifest.json
```

O gerador atual aceita nomes relativos seguros em JSON, CSV, XML, PDF, XLSX, Parquet e TXT; não interpreta nem produz internamente todos esses formatos. Gera JSON na demonstração. Inventários exportados devem vir de serializers por lista positiva. Proibidos: certificados/chaves privadas, senhas, tokens, segredos, raciocínio privado do modelo e configuração privada de infraestrutura. A verificação de marcadores de credenciais é uma defesa complementar; não detecta todos os segredos em arquivos binários nem substitui revisão de conteúdo.

Rejeitam-se caminhos absolutos, travessia, barras invertidas, nomes reservados Windows, caminhos ambíguos, colisões por caixa/normalização Unicode e sobrescrita de pacote existente. O diretório de saída deve ser local, de confiança, exclusivo do aplicativo e protegido por ACL. Não usar a pasta de saída como área gravável por plugins não confiáveis.

Limites atuais: mil arquivos; 100 MiB por arquivo; 500 MiB por pacote; manifesto até 2 MiB. O manifesto é gravado por último: interrupção anterior deixa uma pasta incompleta, sem declaração de conclusão. Recuperação de diretórios incompletos será explícita e não sobrescreverá resultados anteriores.

Verificador rejeita versões desconhecidas, gates incompletos, chaves JSON duplicadas, hashes/tamanhos divergentes, ausências, arquivos extras e links simbólicos/junctions. O hash do manifesto pode ser registrado externamente pelo exportador futuro. Integridade não prova autoria: um atacante que controla arquivos e manifesto pode substituir ambos. Assinaturas, origem confiável e autorização continuam necessárias.

Entrega remota será gerida por fila separada. Lista de entregas vazia significa que nenhum destino foi entregue, e não que a distribuição terminou. Falhas remotas não alteram artefatos locais. Retomada, comparação histórica por empresa/período, restauração autorizada, migrations e backup completo ficam no roadmap; a inspeção e conferência de integridade já funcionam com `python -m pari_core verificar CAMINHO`.
