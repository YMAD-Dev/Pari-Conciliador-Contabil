# Pari — Conciliador Contábil

**Conciliação contábil local, com evidências e trilha de auditoria.** Contil/Pari é um projeto open source em desenvolvimento que organiza dados financeiros e contratos de integração em um núcleo extensível, sem depender de um fornecedor contábil específico.

<p align="center">
  <img src="docs/images/pari-dashboard.png" alt="Painel do Pari Studio com dados sintéticos de demonstração" width="100%">
</p>

<p align="center"><em>Pari Studio · ambiente de demonstração com dados inteiramente sintéticos.</em></p>

> **Estado do projeto:** desenvolvimento ativo. A interface desktop, a persistência local, o cofre do sistema e os conectores iniciais estão implementados. Conexões e leituras de uma implantação devem ser homologadas com suas próprias permissões, perfis e fontes. A conciliação contábil operacional completa continua no roadmap. A demonstração usa dados sintéticos.

## O que é o Pari

O Pari está sendo construído para apoiar equipes contábeis na organização de fontes, conferência de lançamentos e preservação das evidências usadas em cada decisão. A arquitetura separa o núcleo contábil dos conectores para que integrações possam evoluir sem acoplar as regras a um único fornecedor.

O projeto é composto por:

- **Pari Core:** modelos contábeis, regras iniciais, elegibilidade e pacotes auditáveis.
- **Pari SDK:** contratos para conectores, permissões, proveniência e escopo de dados.
- **Pari Studio:** aplicação desktop local para Windows, construída com Electron, React e TypeScript.

## Funcionalidades implementadas

- [Engine contábil](docs/ENGINE.md): empresa e exercícios, extração delimitada, OCR local seletivo, deduplicação com origens, correspondência com partidas múltiplas, conferência documental e saldos, resultados persistentes e relatório auditável. Integra-se ao coordenador visual; fechamento operacional depende das evidências e dos gates.

- [Automação visual](docs/WORKFLOW.md): canvas com estados reais, coleta nas fontes configuradas e autorizadas, checkpoints por documento, pausa, retomada, invalidação e detalhes contextuais.
- [Assistente e AI Bridge](docs/AI_BRIDGE.md): pedidos de conciliação, conversas persistentes, propostas revisáveis, acompanhamento e cancelamento no mesmo workflow; modo local de comandos, OpenAI opcional no host e servidor MCP stdio com escopo por conexão.
- [Localização automática de pastas](docs/FOLDER_DISCOVERY.md) por nome, similares e documentos, com confirmação de alternativas ou ausência no próprio fluxo.
- Modelos canônicos com valores monetários em centavos inteiros e proveniência explícita.
- Validação inicial de partidas simples e compostas e de saldos bancários.
- Contratos de conectores, controle de permissões e validação de respostas de elegibilidade.
- Conexão Nibo Contador por MCP/OAuth no host, com descoberta de ferramentas, leitura de clientes e coleta delimitada de documentos recebidos/protocolos no workflow. O adaptador financeiro REST legado permanece separado.
- Descoberta PostgreSQL somente leitura, diretório e contexto local versionado, com contagens e períodos opcionais por empresa elegível e regras privadas revisadas. Esses agregados não produzem balancete nem conciliação.
- Criação e verificação de pacotes locais com inventário e hashes dos arquivos.
- Interface desktop com configuração inicial, demonstração sintética, central de conectores e armazenamento SQLite local.
- Cofre local de credenciais protegido pelo recurso de armazenamento seguro do sistema operacional.
- Pastas locais e de rede, navegação de metadados e preparação de documentos em fila persistente, com atividade vigente da empresa, hashes e registro das origens. Veja o [guia de documentos](docs/DOCUMENTOS.md).
- [Google Drive para computador](docs/GOOGLE_DRIVE.md), usando pastas disponíveis no Windows, com recibo local separado do estado de sincronização na nuvem.
- [OneDrive e SharePoint por Microsoft Graph](docs/MICROSOFT_365.md), com autenticação própria, seleção de biblioteca/pasta, índice de metadados, uploads retomáveis e recibos verificados.
- Vínculos de pastas com empresas, atualização manual do índice e fila de saída para pacotes com manifesto, validações e revisão explícita.
- [Aquisição fiscal NF-e](docs/FISCAL.md): certificados A1 e senhas no Cofre, provedor de planilha protegida, worker NFePHP separado, fila por CNPJ/NSU, gestão de resumos/XMLs/eventos e exportação. Cobertura fiscal e assinatura permanecem explicitamente pendentes de validação.

O registro de conectores ainda não instala nem executa plugins de terceiros. Nenhum fornecedor deve ser considerado suportado antes da implementação e homologação do respectivo conector.

## Capturas de tela

A imagem acima mostra o painel desktop. O projeto também contém uma jornada responsiva para telas menores:

![Central de conectores do Pari em viewport móvel](docs/images/pari-connectors-mobile.png)

As duas capturas usam exclusivamente conteúdo sintético.

A [tela de documentos fiscais e seu passo a passo](docs/FISCAL.md) também incluem uma captura do pacote portátil com dados sintéticos.

## Instalação para desenvolvimento

### Requisitos

- Python 3.12 ou superior.
- Node.js 22.12 ou superior e npm.
- Windows para executar o aplicativo desktop e validar o cofre nativo desta versão.

### Obter o código

```powershell
git clone https://github.com/YMAD-Dev/Pari-Conciliador-Contabil.git
cd Pari-Conciliador-Contabil
```

### Executar o núcleo

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
python -m pari_core demo
```

A demonstração cria e verifica um pacote temporário com dados sintéticos. Ela não acessa APIs, pastas de clientes ou sistemas contábeis.

### Executar o Pari Studio

Em outro terminal, na raiz do repositório:

```powershell
cd apps/studio
npm ci
npm run build
npm start
```

O processo de desenvolvimento precisa encontrar `python` no `PATH`. Para selecionar outro executável Python, passe `--engine-python=C:\caminho\para\python.exe` ao iniciar o Electron.

Na primeira execução, o aplicativo abre o onboarding e cria seus dados locais em `%LOCALAPPDATA%\Pari\Studio`. Esses dados ficam fora da pasta do repositório.

### Gerar o pacote portátil para Windows

Com o ambiente virtual do projeto ativo, instale a ferramenta de empacotamento e execute:

```powershell
python -m pip install pyinstaller==6.16.0
cd apps/studio
npm ci
npm run package:desktop
```

O pacote é gerado em `artifacts/`, ignorado pelo Git. A máquina de destino não precisa ter Python ou Node.js. Esta etapa gera uma compilação local; o projeto ainda não publica um instalador assinado nem uma release oficial.

## Testes e validações

Na raiz do repositório:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q pari_core pari_models pari_sdk
```

Para validar a interface no Chromium:

```powershell
cd apps/studio
npm ci
npx playwright install chromium
npm run test:desktop
```

Os testes usam fixtures sintéticas. Eles verificam contratos e jornadas de interface; não equivalem à homologação com fornecedor ou à validação de uma conciliação operacional.

## Privacidade e segurança

- O modo de demonstração usa dados sintéticos.
- Dados da aplicação e o cofre ficam no computador local.
- Não inclua credenciais, certificados, bancos de dados, arquivos de clientes ou configurações privadas em issues, pull requests ou commits.
- Plugins externos não são executados nesta versão.
- Consulte [Segurança](docs/SEGURANCA.md) e [Política para vulnerabilidades](SECURITY.md) antes de reportar problemas.

## Acompanhar o desenvolvimento

O trabalho é organizado por sprints no [roadmap](docs/ROADMAP.md). Associe issues e pull requests a uma sprint e registre estimativa e tempo efetivamente investido. O [guia de acompanhamento](docs/ACOMPANHAMENTO.md) define o processo; o [template de pull request](.github/PULL_REQUEST_TEMPLATE.md) mantém o registro próximo das alterações.

## Contribuir

Correções, documentação e propostas de melhoria são bem-vindas. Antes de começar, leia [CONTRIBUTING.md](CONTRIBUTING.md), confira as issues existentes e descreva o problema ou a mudança proposta. Mudanças que anunciem suporte a integrações precisam incluir evidência de contrato e homologação.

## Licença

Distribuído sob a licença [Apache 2.0](LICENSE). Consulte também [docs/LICENCIAMENTO.md](docs/LICENCIAMENTO.md).

## Links

- [Repositório](https://github.com/YMAD-Dev/Pari-Conciliador-Contabil)
- [Roadmap](docs/ROADMAP.md)
- [Arquitetura](docs/ARQUITETURA.md)
- [SDK e conectores](docs/SDK.md)
- [Contrato de leitura contábil](docs/CONTRATO_CONTABIL.md)
- [Estado e limites das integrações](docs/INTEGRACOES.md)
- [Segurança](docs/SEGURANCA.md)


### Nibo Contador (MCP)

The Studio catalog now connects to Nibo Contador using its official MCP URL and browser OAuth authorization. No manual company identifier or API token is required. See [connection instructions and limits](docs/NIBO_MCP.md). User account consent is required to validate the authenticated connection.


### Company source context

Alterdata connections can display a private company directory and source map using a reviewed installation profile. Collection stays blocked until current eligibility is supplied by the configured provider. See [source context and limits](docs/SOURCE_CONTEXT.md).

O Studio permite importar a configuração privada do provedor de atividade, vincular credenciais OAuth ao Cofre e renovar a confirmação pela tela **Empresas e fontes**. Consulte o [contrato e as instruções do provedor privado](docs/ELIGIBILITY_PROVIDER.md). Regras de vínculo revisadas permitem consultar catálogos compartilhados, como o plano atribuído à empresa, mantendo o filtro de origem.
