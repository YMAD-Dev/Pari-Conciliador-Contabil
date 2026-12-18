# Desenvolvimento do Pari

- Comunicar interface, documentação e mensagens ao usuário em português brasileiro.
- Manter dependência `core → SDK/modelos`; nunca importar implementação privada no core.
- Tratar fornecedores/repositórios como conectores opcionais, sem anunciar suporte antes de teste real.
- Não incluir dados reais, configuração de implantação, caminhos internos, tokens, senhas ou certificados.
- Usar centavos inteiros; ausência de saldo/documento não significa zero; preservar identificador externo e proveniência.
- Não inventar rubricas, juros, retenções ou componentes por diferença. Separar provisão, pagamento e guias, e consultar escrituração existente antes de propor baixa.
- Aprovação exige todos os gates obrigatórios e evidência real. Fixtures da demonstração não validam conciliação operacional.
- Plugins de terceiros ficam sem execução até existir isolamento efetivo de processo, permissões e cofre restritos.
- Validar mudanças com `python -m unittest discover -s tests -v`, `python -m compileall -q pari_core pari_models pari_sdk` e demonstração isolada.
- Mudança em modelos exige regenerar schemas e revisar compatibilidade; instalação limpa e inspeção de pacote de distribuição antes de publicação.
- Commit, push, publicação, migração compartilhada e deploy exigem autorização explícita aplicável.
