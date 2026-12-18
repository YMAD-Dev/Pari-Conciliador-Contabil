# SDK público — contrato 1.0.0

Cada conector normaliza registros para os modelos canônicos, preservando identificadores externos, fonte, localizador, hash, versão e instante. O engine jamais consulta schemas específicos de fornecedores.

As quatorze categorias são: sistema contábil; diretório de empresas; elegibilidade; financeiro; bancário; repositório de documentos; repositório de saída; fiscal; certificados; senhas de certificados; folha; IA; notificações; exportação contábil. `pari_sdk/contracts.py` define os protocolos. Capacidades disponíveis são declaradas no manifesto; não se exige sincronização de um provedor que apenas envia notificações.

Manifesto obrigatório: ID, nome, versão semântica, autor, licença, major do SDK, categoria, entry point, capacidades, schema de configuração, autenticação, permissões, dependências, distribuição e SHA-256. O JSON Schema e `ConnectorManifest.parse` rejeitam campos inesperados e SDK incompatível. A versão inicial aceita versões numéricas estáveis do conector; pré-lançamentos exigirão extensão do contrato.

Registro aceita múltiplas instâncias com contextos separados. Permissões não concedidas impedem registro. Operação não anunciada resulta em `UNSUPPORTED_CAPABILITY`. O catálogo público omite conectores privados. Catálogo é uma visão em memória; publicação e descoberta remota não existem nesta entrega.

`validate_sync_page` valida versão canônica, tipos recursivos, organização, empresas e instância de origem. É obrigatório chamar essa barreira após normalizar respostas de processos externos. Paginação e limites de lote precisam ser aplicados pelo host futuro. Identidade estável do fato permanece independente da versão de regras e do cursor para evitar duplicidade ao reprocessar.

O adaptador experimental `pari_sdk.adapters.nibo.NiboFinancialConnector` normaliza agendamentos financeiros via `AuthorizedJsonTransport`. O protocolo transporta uma referência de credencial, não o segredo. O adaptador ainda não está conectado ao host do Studio nem foi validado contra conta Nibo; não é suporte operacional anunciado. Veja [estado das integrações](INTEGRACOES.md).

Erros estruturados usam código e indicação de retentativa; a mensagem não transporta resposta bruta, URL privada, token ou conteúdo de certificado. Auditoria usa IDs de evento/instância/empresa/correlação e resultado. Implementação de transporte e persistência da auditoria são futuras.

## Execução de terceiros

O registro desta versão **não importa nem executa entry points**. A instalação executável fica indisponível até a implementação de processo isolado com ACL/conta restrita, concessões por empresa e operação, mounts específicos, política de saída de rede, canal de segredos e limites de CPU/memória/tempo. Um subprocesso sem restrições não constitui isolamento suficiente.

Antes de instalar: validar manifesto e dependências, compatibilidade, digest do artefato recebido, assinatura quando exigida, licença e consentimento local. Atualização é atômica e permite rollback; revogação encerra novas chamadas; remoção preserva históricos e referências. SHA-256 no manifesto sozinho não comprova integridade de pacote não recebido nem autoria confiável.

Conectores privados são empacotados e mantidos fora da árvore pública. Somente o administrador escolhe a instalação; o host não envia seu código a catálogos. O SDK será distribuível sem depender de conectores.

## Conector REST configurável — estudo

Previsto para APIs documentadas e autorizadas, com base URL, autenticação por referência de cofre, endpoints, paginação, mappings fiscais/status, timeouts, limites e intervalos pela interface. Conectores especializados continuam necessários para lógica complexa.

Antes de oferecer execução: allowlist de hosts/esquemas, bloqueio de loopback/link-local/metadata e IPs não autorizados, resolução DNS controlada, revalidação de redirects/DNS, limites de resposta e proibição de encaminhar credenciais entre origens. Redes privadas só mediante concessão explícita do administrador. Não há cliente REST genérico implementado nesta versão.
