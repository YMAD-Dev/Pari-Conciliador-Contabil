# Microsoft 365 no Pari

O conector desktop usa Microsoft Graph para OneDrive e SharePoint Online. Oferece seleção de biblioteca/pasta, leitura de metadados, preparação de arquivos e entrega de pacotes revisados. Cada instalação cadastra seu próprio aplicativo e autoriza sua conta.

## Registrar o aplicativo

1. No [Microsoft Entra](https://entra.microsoft.com/), abra **Entra ID → Registros de aplicativo → Novo registro**. Use um nome como **Pari Desktop** e selecione os tipos de conta adequados à sua organização.
2. Em **Autenticação**, adicione a plataforma **Aplicativos móveis e desktop** e o retorno `http://localhost/callback`. Habilite o cliente público conforme a política da organização.
3. Em **Permissões de API**, escolha permissões **delegadas** do Microsoft Graph. OneDrive de entrada usa `Files.Read`; saída ou entrada/saída usam `Files.ReadWrite`. O conector SharePoint solicita `Sites.Selected`.
4. Registre os IDs públicos do aplicativo e do diretório. O cliente desktop não utiliza segredo de aplicativo.
5. No Pari, abra **Integrações → Adicionar Microsoft 365**, informe esses IDs, o serviço e a finalidade. Para SharePoint, informe o endereço do site, inclusive o site raiz quando aplicável.
6. Conclua a entrada no navegador e selecione a biblioteca e a pasta. A pasta confirmada limita as operações da conexão.

Referências oficiais: [registro de aplicativo](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app), [redirecionamentos locais](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url) e [autenticação MSAL Node](https://learn.microsoft.com/en-us/entra/msal/javascript/node/acquire-token-requests).

## Concessão SharePoint

O consentimento a `Sites.Selected` precisa ser acompanhado de uma concessão explícita ao site. Um administrador autorizado faz essa concessão uma vez; o Pari não solicita controle de todos os sites para executar suas operações normais.

Em uma sessão administrativa do Microsoft Graph, use o ID real do site e o ID do aplicativo da sua instalação:

```http
POST https://graph.microsoft.com/v1.0/sites/{site-id}/permissions
Content-Type: application/json

{
  "roles": ["write"],
  "grantedToIdentities": [{
    "application": {
      "id": "{id-publico-do-aplicativo-pari}",
      "displayName": "Pari Desktop"
    }
  }]
}
```

Use `read` para uma concessão apenas de leitura. A chamada administrativa exige a permissão e o papel indicados pela Microsoft; ela não faz parte dos escopos de operação do conector. [Permissões Selected](https://learn.microsoft.com/en-us/graph/permissions-selected-overview) e [concessão ao site](https://learn.microsoft.com/en-us/graph/api/site-post-permissions?view=graph-rest-1.0).

## Operação e segurança

O host Electron usa a biblioteca oficial MSAL Node e código de autorização com PKCE. Cache de autenticação e URLs temporárias de upload ficam no Cofre do sistema. IDs de recursos permanecem na configuração privada; tokens não são enviados ao renderer, ao SDK Python ou aos perfis exportados.

O conector verifica a ancestralidade dos recursos em relação à pasta selecionada, recusa atalhos remotos e valida os destinos de paginação. Downloads usam a versão observada antes e depois da leitura. URLs pré-autorizadas de download/upload recebem requisições sem o bearer token do Graph.

A indexação consulta apenas metadados. A fila mantém checkpoints e tenta delta na pasta selecionada; quando o serviço não oferece delta nesse escopo, usa navegação recursiva delimitada. O conector não amplia a consulta para o drive inteiro como alternativa. A atualização é manual e os cursores ficam vinculados ao recurso autorizado. [Delta no Graph](https://learn.microsoft.com/en-us/graph/api/driveitem-delta?view=graph-rest-1.0).

As entregas criam pastas novas e usam sessões de upload retomáveis. O recibo só é confirmado depois da releitura dos arquivos e da comparação de hashes e inventário. Repetições verificam a entrega existente; conflitos preservam o destino. Erros de autorização ou limite remoto são mostrados sem retornar respostas brutas do fornecedor. [Sessões de upload](https://learn.microsoft.com/en-us/graph/api/driveitem-createuploadsession?view=graph-rest-1.0).

## Limites desta versão

- Até 64 MiB por documento ou entrega e 100 arquivos por entrega, contando o manifesto de origem. Os limites são menores que o máximo do Graph.
- A pasta escolhida fica fixa na conexão. Para mudar seu escopo, cadastre outra conexão; os registros anteriores preservam sua origem.
- A descoberta SharePoint começa por um site informado e concedido. A pesquisa de todos os sites do tenant não é solicitada por padrão.
- Autenticação autônoma de aplicação, certificados de serviço e agendamento contínuo não estão habilitados neste cliente desktop.
- Uma instalação precisa de sua própria homologação. Testes sintéticos e homologação de uma instalação não concedem acesso a outras organizações.
