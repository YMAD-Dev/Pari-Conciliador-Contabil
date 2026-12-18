# Como contribuir

Obrigado por contribuir com o Pari. O projeto ainda está em desenvolvimento; alinhe mudanças de arquitetura e integrações com uma issue antes de iniciar trabalho extenso.

## Fluxo de contribuição

1. Pesquise issues abertas e roadmap para evitar trabalho duplicado.
2. Abra uma issue descrevendo o problema, o resultado esperado e a sprint relacionada.
3. Crie uma branch curta a partir de `main`, por exemplo `fix/validacao-saldo` ou `docs/instalacao`.
4. Faça alterações focadas, inclua ou atualize testes e documentação.
5. Abra um pull request vinculado à issue e preencha o template, incluindo esforço estimado e tempo efetivamente investido.

Use mensagens de commit claras, preferencialmente no padrão Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `refactor:` ou `chore:`.

## Preparar o ambiente

Consulte os requisitos e comandos de instalação no [README](README.md). Para validar o núcleo:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q pari_core pari_models pari_sdk
```

Para alterações no Pari Studio, execute também `npm ci`, `npm run build` e os testes de interface descritos no README.

## Critérios para mudanças

- Use fixtures sintéticas; nunca inclua dados reais de clientes.
- Preserve centavos inteiros, identificadores externos e proveniência.
- Não interprete ausência de documento ou saldo como zero.
- Não anuncie suporte a conector sem teste contratual e homologação documentada.
- Não execute código de plugin externo sem isolamento efetivo no sistema operacional.
- Atualize schemas versionados e avalie compatibilidade quando alterar modelos.
- Descreva limitações e evidências de teste no pull request.

## Segurança

Não abra issue pública para vulnerabilidades. Siga a [política de segurança](SECURITY.md). Nunca envie tokens, senhas, certificados, bancos de dados, perfis privados ou arquivos contábeis em commits, issues ou pull requests.
