# Engine contábil — Sprint 05

A tela **Conciliações** recebe a empresa e até dez exercícios em uma solicitação. Um processo separado confere os documentos preparados, os XMLs fiscais recebidos e os arquivos adicionados pelo seletor nativo. O resultado persiste no computador e separa correspondência bancária, suporte documental, saldos e cobertura.

![Tela de conciliação com empresa e documentos exclusivamente sintéticos](images/sprint05-engine.png)

A coleta remota de todas as fontes, paginação e retomada serão coordenadas na S06. Esta versão trabalha sobre as **evidências disponíveis** e mantém a cobertura remota pendente. Pedido em linguagem natural pertence à S07. Veja o [contrato da conciliação unificada](CONCILIACAO_UNIFICADA.md).

## Usar no aplicativo

1. Configure a fonte e atualize as empresas ativas em Integrações ou Conciliações.
2. Escolha a empresa e informe anos separados por vírgula, por exemplo `2024, 2025`.
3. Documentos preparados e fiscais entram na análise automaticamente. Use **Adicionar evidência** para arquivos adicionais da própria empresa.
4. Clique em **Conciliar exercícios** e acompanhe os resultados por conta e mês.
5. Examine divergências e pendências. **Exportar relatório auditável** salva JSON com todos os fatos, localizadores, hashes, versões e origens. O destino precisa ter nome novo.

Conferência concluída significa que o processamento terminou. O resultado contábil pode continuar pendente ou divergente. O relatório não equivale a pacote de fechamento aprovado; o aplicativo não escreve lançamentos nos provedores.

## Formatos e identidade

| Entrada | Comportamento |
| --- | --- |
| NF-e XML completo 4.00 | Chave, data, total, itens e retenções explícitas; assinatura não verificada |
| Autorizado `autXML` ou transportador | Documento de terceiros, sem atribuição contábil ao consultante |
| Resumo ou evento NF-e | Mantido na aquisição fiscal, insuficiente como documento completo da engine |
| CSV bancário UTF-8 | Cabeçalhos fixos abaixo, datas ISO e valor decimal com ponto |
| XLSX bancário | Aba `Movimentos`, mesmos cabeçalhos; identidade, data e valor como texto; fórmulas rejeitadas |
| OFX | FITID, data, valor e conta; exige TAXID explícito igual ao CNPJ selecionado. Sem TAXID, exige futuro vínculo revisado de titularidade; selecionar empresa não valida sozinho a conta |
| JSON `pari-evidence-1` | Documentos, plano, lançamentos, folha, saldos e declarações de cobertura |
| Modelos canônicos SDK | `from_canonical` aceita contas, lançamentos e movimentos da própria empresa e preserva proveniência. Classificação bancária exige mapa revisado explícito |
| PDF com texto | Extração por página para revisão; texto narrativo não gera lançamentos por inferência |
| PDF sem texto e imagens | OCR seletivo pelo componente local Windows.Media.Ocr, com idioma instalado; revisão obrigatória |
| XLS legado, ZIP, planilhas de outros modelos | Leitura estruturada indisponível nesta versão; pendência explícita |

OCR não é acionado quando a página já tem texto. Este provedor Windows não informa confiança numérica: o relatório registra `null`, sem inventar percentual. Não há API paga. Componente/idioma ausente ou formato incompatível mantém a leitura pendente.

CSV exclusivamente sintético:

```csv
company_tax_id;bank_account;external_id;date;amount;reference;description
04252011000110;bank-1;transaction-1;2025-01-02;-100.00;payment-1;Pagamento sintético
```

No JSON, o envelope é `{"schema":"pari-evidence-1","company_tax_id":"04252011000110","records":[...]}`. Cada registro tem `kind` e `external_id` estável. Valores são centavos inteiros BRL; datas `AAAA-MM-DD`. Tipos aceitos:

- `bank`: `date`, `bank_account`, `amount_minor`, `reference` opcional.
- `chart`: `accounts`, cada conta com `id`, `active` booleano e `bank_account` quando houver classificação bancária revisada.
- `entry`: data, competência opcional `period`, conta bancária, referência, `document_refs` e `components` com `account_id`, `side` (`debit`/`credit`) e `amount_minor`. `existing_entry_id` e `obligation_id`/`purpose` identificam escrituração e obrigações existentes.
- `invoice`: `issuer` ou `recipient` igual ao CNPJ selecionado, data, total, itens e `withholdings` documentadas.
- `payroll`: `period`, `employee_ref`, `stage` (`provision`, `net-payment`, `tax-guide`), componentes com `purpose` e `document_locator`. Detalhe congelado usa `detail_status=FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS` e permanece não validado.
- `balance`: `period`, `bank_account`, `opening_minor` e `closing_minor`. Ausência permanece `null`.
- `coverage`: período, conta, `source_role` (`bank`, `ledger`, `documents`) e `complete` booleano. Declaração documental rastreável não prova que uma consulta esgotou fontes remotas.

O arquivo estruturado é uma declaração de seu produtor. Hash e localizadores preservam origem; não autenticam conteúdo financeiro nem substituem documentos originais. Os testes trazem exemplos sintéticos executáveis. Para desenvolvimento, instale `python -m pip install ".[engine,fiscal]"` antes de empacotar.

## Regras de conferência

Valores ou nomes semelhantes não bastam. A primeira regra exige mesma conta, referência explícita, valores compatíveis e datas de movimento/escrituração próximas em até sete dias. Datas distantes ficam para revisão. Suporta um-para-muitos e muitos-para-um; muitos-para-muitos ambíguos não são combinados por soma.

Partidas devem balancear, usar contas ativas da empresa e ter suporte documental inequívoco. Provisão sem banco fica separada da baixa. Reutilizar lançamento existente ou obrigação/natureza bloqueia duplicação; parcelas legítimas precisam de identidades distintas. Retenções só são conferidas quando documentadas; líquido e impostos não são calculados por diferença.

Folha separa provisão, líquido e guias, com componentes documentados. Provisão não movimenta banco; guias INSS/FGTS/IRRF não compõem artificialmente o pagamento líquido. Exceções congeladas não geram aprovação nem baixa.

Deduplicação reúne identidade/conteúdo iguais e preserva origens. Versões conflitantes ficam fora da correspondência. Saldos são conferidos mensalmente, inclusive entre exercícios; ausência não vira zero. Cobertura exige extrato, escrituração e documentos, além do saldo coincidente. Somatórios fora do limite numérico seguro são bloqueados.

## Limites e testes

Até 16 MiB por arquivo, mil documentos e cem mil fatos por execução; dez mil registros por documento estruturado; PDF até cem páginas e XLSX até 64 MiB descompactados. A interface detalha até cem itens da execução mais recente; relatórios completos e anteriores permanecem exportáveis. Interrupção não declara conclusão contábil.

`npm run test:engine -- <release>` valida o pacote portátil com fontes sintéticas, dois exercícios, seletor nativo, worker, relatório, deduplicação e OCR real Windows. Testes também cobrem formatos, isolamento, valores, múltiplos, ambiguidade, folha congelada, baixas duplicadas e saldos. Eles não comprovam conciliação operacional real.

Trechos de texto PDF/OCR no relatório são limitados a quatro mil caracteres por página para revisão; o arquivo original permanece preservado pelo hash. No Windows, o worker contábil tem limite de memória por processo de 512 MiB e de 1 GiB para seu conjunto de processos, além do prazo de execução. Limites excedidos não produzem aprovação.
