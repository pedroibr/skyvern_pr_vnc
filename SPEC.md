# Skyvern Custom Deployment Specification

## 1. Objetivo deste documento

Este documento é a fonte persistente de contexto para novas conversas e novos
agentes trabalhando neste repositório.

Leia este arquivo antes de propor ou implementar alterações. Ele descreve:

- a arquitetura original do Skyvern;
- as customizações deste fork;
- a diferença entre o MCP oficial e a camada REST de controle Playwright;
- o que já existe e o que ainda não existe;
- os principais fluxos de execução e persistência;
- riscos, limitações e cuidados operacionais;
- o estado conhecido do Git e do deployment.

Este documento é um snapshot técnico. Antes de agir, confirme informações
voláteis com `git status`, `git log`, `git ls-remote`, `docker compose ps` e as
configurações atuais. Atualize este arquivo quando uma mudança alterar
arquitetura, endpoints, persistência, segurança ou operação.

Última revisão estrutural: **2026-07-27**.

## 2. Identidade do repositório

- Diretório: `/root/skyvern`
- Repositório remoto:
  `https://github.com/pedroibr/skyvern_pr_vnc.git`
- Branch principal: `main`
- Commit verificado na última revisão: `03328cc`
- O `main` local e o `origin/main` estavam sincronizados na última revisão.

O histórico deste fork começa com uma importação do projeto, portanto não há
histórico upstream completo disponível localmente para calcular uma diferença
confiável contra o Skyvern original apenas com `git merge-base`.

## 3. Resumo executivo

Este projeto é um fork do Skyvern com duas formas principais de automação:

1. **Skyvern tradicional**
   - Recebe uma task ou workflow.
   - Usa agentes e LLMs para planejar ações.
   - Inspeciona páginas, screenshots e DOM.
   - Executa as ações por meio do Playwright.
   - Mantém runs, blocks, artifacts e resultados.

2. **Controle direto Playwright**
   - Cria uma browser session persistente do Skyvern.
   - Não cria nem executa um workflow Skyvern.
   - Expõe comandos determinísticos, estilo Playwright, por REST.
   - Reutiliza profiles, proxy, slots locais, VNC e storage do Skyvern.
   - Pode usar o LLM de extração do Skyvern na ação `extract`.

Também existe o **MCP oficial do Skyvern**, mas ele não expõe a API de controle
Playwright. O MCP oficial e a API Playwright são implementações separadas.

## 4. Arquitetura geral

### 4.1 Componentes

- `skyvern/`: backend Python.
- `skyvern/forge/`: aplicação FastAPI, rotas e núcleo de execução.
- `skyvern/services/`: serviços de tasks, workflows, scripts e sessões.
- `skyvern/webeye/`: browser engine, Playwright, scraping e ações.
- `skyvern/schemas/`: schemas Pydantic compartilhados.
- `skyvern/client/`: cliente e tipos gerados.
- `skyvern-frontend/`: frontend React, TypeScript e Vite.
- `alembic/`: migrations PostgreSQL.
- `integrations/`: integrações externas.
- `scripts/`: scripts operacionais, incluindo a infraestrutura VNC.

### 4.2 Serviços locais

O `docker-compose.yml` define:

- `postgres`: PostgreSQL 14;
- `skyvern`: backend, browser, VNC/noVNC e API;
- `skyvern-ui`: frontend e artifact server.

Portas publicadas na configuração revisada:

- `8000`: backend;
- `8080`: frontend;
- `9090`: artifact server/frontend auxiliar;
- `6080`: noVNC/WebSocket base;
- `9222`: forwarding CDP.

O backend usa Chromium headful no deployment revisado.

### 4.3 Fluxo tradicional

```text
UI/API
  -> task ou workflow
  -> serviços de execução
  -> agente/LLM planeja ações
  -> webeye executa via Playwright
  -> PostgreSQL + artifacts + gravações
```

Principais conceitos:

- **Task:** automação orientada por prompt e URL.
- **Workflow:** sequência persistida de blocks.
- **Block:** unidade de navegação, ação, extração, código, espera etc.
- **Run:** instância de execução de task ou workflow.
- **PersistentBrowserSession:** sessão de browser reutilizável.
- **BrowserProfile:** archive persistente do user data do Chromium.

## 5. MCP oficial do Skyvern

O MCP oficial é iniciado com:

```bash
skyvern run mcp
```

Implementação:

- `skyvern/cli/run_commands.py`
- `skyvern/cli/mcp.py`
- `integrations/mcp/README.md`

Ele usa `FastMCP` com transporte `stdio`. Na revisão atual, expõe a ferramenta:

```text
skyvern_run_task(prompt, url)
```

Essa ferramenta cria uma task Skyvern tradicional por meio do cliente Skyvern,
espera sua conclusão e devolve output, URL da run e ID.

### 5.1 Limite importante

O MCP oficial **não** oferece ferramentas para:

- criar uma Playwright session;
- obter snapshot;
- clicar ou preencher diretamente;
- executar JavaScript;
- usar a ação `extract` da API Playwright;
- fechar a Playwright session.

Se existe um MCP externo consumindo a API Playwright, seu adaptador não está
versionado neste repositório na revisão atual.

## 6. API REST de controle Playwright

### 6.1 Arquivos principais

- Rotas: `skyvern/forge/sdk/routes/playwright_sessions.py`
- Schemas: `skyvern/schemas/playwright_sessions.py`
- Serviço: `skyvern/services/playwright_session_service.py`
- Documentação de uso: `PLAYWRIGHT_CONTROL_API.md`

As rotas são registradas em `skyvern/forge/sdk/routes/__init__.py` e servidas
sob o prefixo `/v1`.

### 6.2 Endpoints

| Método | Endpoint | Finalidade |
| --- | --- | --- |
| `POST` | `/v1/playwright/sessions` | Criar sessão |
| `POST` | `/v1/browser_profiles/{profile_id}/playwright_sessions` | Criar sessão com profile |
| `GET` | `/v1/playwright/sessions/{id}` | Consultar sessão |
| `POST` | `/v1/playwright/sessions/{id}/actions` | Executar ação |
| `GET` | `/v1/playwright/sessions/{id}/snapshot` | Obter snapshot |
| `GET` | `/v1/playwright/sessions/{id}/screenshot` | Obter screenshot |
| `GET` | `/v1/playwright/sessions/{id}/downloads` | Listar downloads |
| `POST` | `/v1/playwright/sessions/{id}/downloads/{download_id}/signed-url` | Gerar URL temporária |
| `POST` | `/v1/playwright/sessions/{id}/close` | Fechar sessão |
| `GET` | `/v1/public/browser_sessions/{id}` | Metadados do viewer público |

As rotas privadas usam a autenticação de organização existente no Skyvern. O
viewer público usa token JWT específico.

### 6.3 Criação de sessão

`PlaywrightSessionService.create_session`:

1. Resolve o proxy do request ou do browser profile.
2. Cria uma `PersistentBrowserSession`.
3. Define `runnable_type="playwright_session"`.
4. Inicializa ou recupera um `BrowserState`.
5. Obtém a working page.
6. Retorna o mesmo ID nos campos `playwright_session_id` e
   `browser_session_id`.

Campos de criação:

- `browser_profile_id`
- `storage_connection_id`
- `timeout`
- `proxy_location`
- `proxy_url`
- `url`
- `extensions`

Timeout:

- mínimo: 5 minutos;
- padrão: 60 minutos;
- máximo: 1440 minutos;
- atividade não renova o timeout automaticamente.

### 6.4 Ações suportadas

- `goto`
- `click`
- `fill`
- `press`
- `type`
- `scroll`
- `mouse_move`
- `mouse_click`
- `wait_for_selector`
- `wait`
- `evaluate`
- `screenshot`
- `snapshot`
- `extract`
- `download`

Observações:

- `click` aceita selector ou coordenadas.
- `press` e `type` podem operar no selector ou no teclado ativo.
- `evaluate` executa uma expressão JavaScript na página.
- `screenshot` retorna PNG em base64.
- `snapshot` retorna texto e até 75 elementos interativos.
- Falhas de ação são convertidas em resposta com
  `status: "failed"`; normalmente não se deve depender apenas do status HTTP.
- `download` arma `page.expect_download()` antes do clique, usa o caminho do
  arquivo concluído fornecido pelo Playwright (com `save_as` como fallback),
  valida que o arquivo e o objeto remoto não estão vazios e têm o mesmo
  tamanho, envia ao bucket S3/R2 resolvido para a sessão e retorna metadados
  com URL assinada;
- a URL de download aparece tanto em `download_url` no nível superior da
  resposta quanto em `result.download_url`, para simplificar adaptadores MCP.

### 6.5 Buckets e downloads

A branch `feature/playwright-s3-downloads` introduz conexões S3 compatíveis por
organização, com suporte explícito a Cloudflare R2.

Recursos:

- UI `Buckets` em `/buckets`;
- CRUD em `/v1/storage_connections`;
- teste de acesso com `HeadBucket`;
- credenciais write-only cifradas com AES-GCM;
- access key mascarada nas respostas;
- bucket default da organização;
- bucket default opcional por browser profile;
- override opcional ao abrir uma browser session;
- registro persistente em `browser_session_downloads`;
- upload e URL GET assinada;
- endpoint para gerar uma nova URL quando a anterior expirar.

Precedência:

1. `storage_connection_id` do request de criação da sessão;
2. `default_storage_connection_id` do profile;
3. conexão marcada como default na organização;
4. nenhuma conexão.

O `storage_connection_id` resolvido é gravado na persistent browser session,
de modo que alterações posteriores no profile não mudam uma sessão já aberta.

Os objetos usam:

```text
{key_prefix}/playwright/{organization_id}/{browser_session_id}/{download_id}/{filename}
```

O `app.STORAGE` tradicional permanece global e inalterado. Downloads diretos
usam `StorageConnectionService`, que cria um cliente S3 a partir da conexão
da sessão. Isso evita trocar o storage de artifacts/workflows por request.

As URLs assinadas não são persistidas no banco. Elas são bearer tokens
temporários gerados sob demanda.

### 6.6 Extração com LLM

`extract` é diferente das demais ações:

1. Coleta contexto da página com Playwright.
2. Coleta texto, links, imagens, elementos interativos e itens.
3. Pode navegar por scroll ou botão de próxima página.
4. Envia o contexto para `app.EXTRACTION_LLM_API_HANDLER`.
5. Valida/preenche o resultado quando um schema é fornecido.

Modos de paginação:

- `none`
- `auto`
- `scroll`
- `click`

O modo `auto`:

- tenta um `next_selector` fornecido;
- procura controles visíveis com textos como `next`, `load more`, `próximo`,
  `carregar mais` e equivalentes;
- usa scroll quando não encontra controle de próxima página;
- usa uma única página quando a página não é rolável.

Limites relevantes:

- até 50 passos configuráveis;
- padrão de 5 passos quando há paginação;
- até 200 itens por contexto;
- prompt de contexto truncado em aproximadamente 120 mil caracteres.

## 7. Browser sessions, slots e VNC

### 7.1 Slots locais

O ambiente local usa slots para permitir múltiplas sessões simultâneas.
Configuração padrão:

- 10 slots;
- displays começando em `:99`;
- CDP começando em `9223`;
- VNC começando em `5900`;
- WebSocket/noVNC começando em `6080`.

O `PersistentSessionsManager` aloca e libera esses recursos.

### 7.2 Streaming

O script `scripts/start_vnc_streaming.sh` inicia, para cada slot:

- Xvfb;
- x11vnc;
- websockify/noVNC.

O backend funciona como proxy WebSocket entre o frontend e o VNC do slot.

### 7.3 Viewer público

Ao criar uma Playwright session, a resposta pode conter:

- `app_url`: viewer autenticado;
- `public_app_url`: viewer público read-only com JWT na query string.

O JWT:

- é assinado com a configuração do backend;
- contém session ID, organization ID e escopo;
- expira com a sessão;
- deixa de funcionar quando a sessão é fechada.

O backend inicia o canal público com `interactor="agent"`. Mensagens de teclado
e mouse do viewer são bloqueadas no proxy VNC. O frontend também apresenta a
sessão como view-only.

Arquivos principais:

- `skyvern/forge/sdk/routes/streaming/vnc.py`
- `skyvern/forge/sdk/routes/streaming/channels/vnc.py`
- `skyvern-frontend/src/components/BrowserStream.tsx`
- `skyvern-frontend/src/routes/browserSessions/PublicBrowserSession.tsx`

## 8. Browser profiles

### 8.1 Finalidade

Um browser profile mantém dados do Chromium entre sessões, incluindo:

- cookies;
- local storage;
- sessões autenticadas;
- preferências;
- outros dados do user data directory.

Profiles têm UI própria no frontend em:

```text
skyvern-frontend/src/routes/browserProfiles/
```

### 8.2 Abertura

Ao iniciar uma sessão com profile:

1. O profile é recuperado do storage.
2. O conteúdo é copiado para um diretório temporário.
3. Arquivos de lock/transitórios do Chromium são ignorados.
4. A cópia é usada como `user_data_dir`.

São ignorados, entre outros:

- `DevToolsActivePort`
- `LOCK`
- `SingletonCookie`
- `SingletonLock`
- `SingletonSocket`
- arquivos terminados em `.lock`

### 8.3 Fechamento e persistência

Ao fechar normalmente:

1. O browser state é removido da memória.
2. O Chromium é fechado.
3. O diretório da sessão é salvo de volta no browser profile associado.
4. Uma cópia também pode ser exportada usando o ID da browser session.
5. Endereço e recursos locais são liberados.
6. A sessão é marcada como concluída no banco.

Consequências:

- sempre fechar uma sessão com profile;
- uma falha abrupta pode perder alterações recentes;
- duas sessões concorrentes com o mesmo profile podem sobrescrever uma à outra;
- não foi encontrado lock exclusivo por profile.

### 8.4 Campos customizados

Browser profiles também podem ter:

- `proxy_url` default;
- `openrouter_api_key` default.
- `default_storage_connection_id` para downloads.

A API não devolve a chave OpenRouter, apenas
`has_openrouter_api_key`.

## 9. Proxy

Prioridade de proxy para uma Playwright session:

1. `proxy_url` enviado no request;
2. `proxy_url` default do browser profile;
3. proxy gerenciado/configurado no ambiente.

O fork inclui:

- proxy por request;
- proxy persistido em browser sessions;
- proxy default por profile;
- integração Bright Data;
- mapeamento de país e cidade;
- instalação da CA Bright Data;
- normalização do endereço enviado ao Playwright, separando server,
  username e password.

Arquivos principais:

- `skyvern/webeye/browser_factory.py`
- `skyvern/webeye/persistent_sessions_manager.py`
- `skyvern/schemas/runs.py`
- `skyvern/forge/sdk/schemas/browser_profiles.py`

## 10. OpenRouter

O fork adiciona overrides e defaults OpenRouter:

- API key por run;
- API key default no browser profile;
- modelo default no workflow;
- resolução de prioridades antes da execução.

Arquivos principais:

- `skyvern/services/workflow_service.py`
- `skyvern/services/block_service.py`
- `skyvern/forge/sdk/api/llm/api_handler_factory.py`
- `skyvern/forge/sdk/schemas/browser_profiles.py`
- `skyvern/forge/sdk/workflow/models/workflow.py`

O campo da chave é excluído das respostas Pydantic e redigido pelo middleware
de request logging. Na revisão atual, a chave é armazenada como string em texto
simples no banco; não há criptografia at-rest específica para esse campo.

## 11. Customização de ActionBlock

O fork adiciona `press_enter_after_fill` a Action Blocks.

Quando habilitado, após uma ação `INPUT_TEXT` bem-sucedida, o agente pressiona
`Enter` na página atual.

A opção atravessa:

- schemas Python;
- modelo do workflow;
- serviço de workflow/script;
- execução em `skyvern/forge/agent.py`;
- tipos e UI do editor de workflow.

## 12. O que existe

- Skyvern tradicional completo para tasks e workflows.
- MCP oficial com `skyvern_run_task`.
- API REST Playwright com controle direto.
- Browser sessions persistentes.
- Dez slots locais configuráveis.
- Profiles persistentes e UI de gerenciamento.
- Proxy por request e profile.
- Viewer VNC autenticado.
- Viewer público read-only.
- Cleanup periódico de sessões Playwright expiradas.
- Screenshot e snapshot.
- Extração estruturada com LLM e paginação.
- Defaults/overrides OpenRouter.
- `press_enter_after_fill` em Action Blocks.
- Conexões Cloudflare R2/S3 por organização.
- UI `Buckets`.
- Bucket geral, bucket por profile e override por browser session.
- Ação Playwright `download`.
- Upload de downloads e URLs S3 assinadas.
- Histórico persistente de downloads por browser session.

## 13. O que não existe ou não foi encontrado

- Ferramentas MCP nativas para a API Playwright.
- Endpoint MCP remoto para a API Playwright.
- Testes unitários ou de integração específicos para
  `PlaywrightSessionService`.
- Lock por sessão envolvendo chamadas concorrentes de `/actions`.
- Lock exclusivo para uso de um browser profile.
- Renovação automática de sessão baseada em atividade.
- API dedicada para abas, frames, cookies ou local storage.
- Streaming de comandos Playwright por WebSocket.
- Garantia de persistência do profile em crash abrupto.
- Criptografia específica at-rest da OpenRouter API key do profile.

## 14. Riscos e débitos conhecidos

### 14.1 Segurança

- O `docker-compose.yml` revisado contém credenciais reais de proxy
  versionadas. Nunca copie seus valores para logs, documentação, respostas ou
  novos arquivos. Essas credenciais devem ser tratadas como comprometidas,
  rotacionadas e movidas para secrets/env em uma alteração futura autorizada.
- A porta `9222` é publicada em todas as interfaces. Quando houver Chrome/CDP
  respondendo nessa porta, isso pode expor controle de browser sem a
  autenticação da API Skyvern.
- O `public_app_url` carrega um bearer token na URL. Embora limitado e
  temporário, ele pode aparecer em histórico, logs ou referrers.
- `evaluate` oferece execução arbitrária de JavaScript para quem possui a API
  key da organização; isso é esperado, mas deve ser considerado ao ampliar
  permissões.
- URLs assinadas de downloads são bearer tokens e podem ser reutilizadas até
  expirar. Não devem aparecer em logs.
- Endpoints S3 configuráveis fazem o backend realizar conexões de saída. A
  validação atual exige URL HTTP/HTTPS sem credenciais, query ou fragment, mas
  deployments multi-tenant devem considerar allowlist de hosts e proteção
  adicional contra SSRF/DNS rebinding.
- A segurança at-rest das credenciais depende de
  `ENCRYPTOR_AES_SECRET_KEY`; o valor default de desenvolvimento não deve ser
  usado em produção.

### 14.2 Concorrência e consistência

- Não há serialização explícita de ações concorrentes na mesma page.
- Profiles concorrentes têm semântica semelhante a last-close-wins.
- O estado vivo do browser fica em memória no processo do backend.
- Reinícios podem reconstruir estado a partir do banco/profile, mas não
  garantem continuidade exata de uma página não persistida.

### 14.3 Observabilidade e contrato

- Ação com falha pode responder HTTP 200 com `status: "failed"`.
- `error=str(exc)` pode devolver detalhes internos do Playwright ao cliente.
- Não há suíte de regressão própria da API nova.
- A extração trunca contexto e pode omitir conteúdo em páginas grandes.

### 14.4 Operação e disco

- `artifacts/` e `har/` podem crescer vários gigabytes.
- O build Docker completo precisa de vários gigabytes livres.
- Em 2026-07-27, uma tentativa de rebuild falhou por falta de espaço.
- O cache de build Docker foi removido, liberando aproximadamente 3,5 GB.
- Nunca apague `artifacts/`, `har/`, `browser_sessions/` ou dados do PostgreSQL
  sem autorização explícita e sem resolver exatamente o alvo.

## 15. Estado de deployment verificado

Em 2026-07-27:

- PostgreSQL estava saudável.
- Backend estava saudável.
- Frontend estava ativo.
- A API Playwright e a ação `extract` apareciam no OpenAPI em execução.
- `main` e `origin/main` apontavam para `03328cc`.
- O commit `03328cc` altera apenas
  `skyvern/webeye/browser_factory.py`.
- Embora a imagem Docker tenha sido criada antes do timestamp do commit, o
  arquivo já estava presente na imagem com o mesmo checksum do `HEAD`. A imagem
  foi construída a partir da alteração ainda não commitada e depois o commit
  foi criado.
- Portanto, `03328cc` já estava efetivamente em produção e nenhum restart foi
  necessário.

Não use timestamps de imagem como única prova da versão implantada. Compare:

1. arquivos alterados pelo commit;
2. checksum no host;
3. checksum dentro da imagem;
4. checksum dentro do container;
5. comportamento/OpenAPI.

O backend não expunha `/health` na revisão. Use o healthcheck do Docker e/ou
`/openapi.json` para uma verificação HTTP de leitura.

## 16. Histórico resumido das customizações

### Janeiro de 2026

- VNC no Docker.
- Múltiplos slots de sessões locais.
- Ajustes de streaming e limpeza de browser address.
- Persistência de browser sessions em volume.
- Tratamento de profiles ausentes.
- Proxy geográfico e Bright Data.
- Proxy por request.
- Overrides OpenRouter por run.

### Maio de 2026

- UI de browser profiles.
- Sessions resilientes baseadas em profile.
- Proxy default por profile.
- API REST Playwright.
- Viewer público read-only.
- Cleanup de sessões Playwright expiradas.
- Ação `extract` com LLM e paginação.
- Remoção de locks transitórios ao copiar profiles.
- API key OpenRouter default por profile.
- Modelo OpenRouter default por workflow.
- `press_enter_after_fill`.
- Normalização de proxy para Playwright.

Branches históricas relevantes no remoto:

- `feat/browser-profiles-ui`
- `feat/browser-session-proxy-url`
- `feat/playwright-control-mode`
- `feat/playwright-extract-action`
- `feature/profile-openrouter-api-key`
- `local-multi-sessions`
- `v13/proxy`
- `v14`

## 17. Mapa de arquivos

| Área | Arquivos principais |
| --- | --- |
| API app | `skyvern/forge/api_app.py` |
| Rotas Playwright | `skyvern/forge/sdk/routes/playwright_sessions.py` |
| Schemas Playwright | `skyvern/schemas/playwright_sessions.py` |
| Serviço Playwright | `skyvern/services/playwright_session_service.py` |
| Documentação Playwright | `PLAYWRIGHT_CONTROL_API.md` |
| Rotas de buckets | `skyvern/forge/sdk/routes/storage_connections.py` |
| Schemas de buckets | `skyvern/schemas/storage_connections.py` |
| Serviço de buckets/downloads | `skyvern/services/storage_connection_service.py` |
| UI Buckets | `skyvern-frontend/src/routes/storageConnections/` |
| Sessões persistentes | `skyvern/webeye/persistent_sessions_manager.py` |
| Browser factory/proxy/profile | `skyvern/webeye/browser_factory.py` |
| Browser manager | `skyvern/webeye/real_browser_manager.py` |
| Browser state | `skyvern/webeye/real_browser_state.py` |
| Rotas de profiles | `skyvern/forge/sdk/routes/browser_profiles.py` |
| Schemas de profiles | `skyvern/forge/sdk/schemas/browser_profiles.py` |
| Models do banco | `skyvern/forge/sdk/db/models.py` |
| Migration buckets/downloads | `alembic/versions/2026_07_27_1200-7e4c2a1b9d6f_add_storage_connections_and_downloads.py` |
| Queries do banco | `skyvern/forge/sdk/db/agent_db.py` |
| VNC routes | `skyvern/forge/sdk/routes/streaming/vnc.py` |
| VNC channel | `skyvern/forge/sdk/routes/streaming/channels/vnc.py` |
| Viewer frontend | `skyvern-frontend/src/components/BrowserStream.tsx` |
| Viewer público | `skyvern-frontend/src/routes/browserSessions/PublicBrowserSession.tsx` |
| UI de profiles | `skyvern-frontend/src/routes/browserProfiles/` |
| MCP server | `skyvern/cli/run_commands.py` |
| Setup MCP | `skyvern/cli/mcp.py` |
| Workflow defaults | `skyvern/services/workflow_service.py` |
| ActionBlock execution | `skyvern/forge/agent.py` |
| Compose | `docker-compose.yml` |
| Entrypoint | `entrypoint-skyvern.sh` |
| VNC startup | `scripts/start_vnc_streaming.sh` |

## 18. Procedimento recomendado para futuras alterações

### 18.1 Antes de editar

1. Ler `AGENTS.md` e este `SPEC.md`.
2. Executar `git status --short --branch`.
3. Preservar alterações existentes do usuário.
4. Identificar se a mudança afeta:
   - Skyvern tradicional;
   - MCP oficial;
   - API Playwright;
   - profiles/sessões;
   - frontend/viewer;
   - banco/migrations;
   - deployment.
5. Verificar espaço com `df -h /` antes de build Docker.

### 18.2 Ao alterar a API Playwright

Avaliar e atualizar em conjunto:

- schema Pydantic;
- rota FastAPI;
- serviço;
- documentação `PLAYWRIGHT_CONTROL_API.md`;
- OpenAPI;
- autenticação;
- timeout e cleanup;
- frontend, se aplicável;
- testes novos;
- este SPEC.

### 18.3 Ao alterar profiles

Avaliar:

- migrations;
- model SQLAlchemy;
- schema Pydantic;
- AgentDB;
- storage local/cloud;
- cópia de user data;
- arquivos de lock;
- persistência no fechamento;
- concorrência;
- UI.

### 18.4 Validação

Usar validação proporcional à mudança:

```bash
ruff check
mypy skyvern
pytest tests/
```

Para frontend:

```bash
cd skyvern-frontend
npm run lint
npm run test
npm run build
```

Evite rodar toda a suíte quando uma validação focada for suficiente e o
ambiente tiver restrição de tempo ou disco. Registre o que foi e o que não foi
executado.

### 18.5 Deployment

Fluxo normal:

```bash
docker compose build skyvern
docker compose up -d skyvern
docker compose ps skyvern
```

Antes de reconstruir:

- confirmar espaço disponível;
- verificar sessões ativas;
- avisar que o restart encerra browser states em memória;
- não remover volumes;
- não apagar artifacts ou profiles sem autorização.

Após reconstruir:

- esperar o healthcheck;
- verificar `/openapi.json`;
- comparar a imagem/container com o commit;
- inspecionar logs de startup sem expor secrets.

## 19. Regras de manutenção deste SPEC

Atualize este arquivo quando:

- um endpoint for criado, removido ou alterado;
- uma nova ferramenta MCP for adicionada;
- o MCP passar a controlar a API Playwright;
- o lifecycle de sessão/profile mudar;
- houver nova migration relevante;
- o modelo de proxy ou OpenRouter mudar;
- novos testes forem adicionados;
- um risco conhecido for corrigido;
- o processo de deployment mudar.

Não registre:

- API keys;
- proxy credentials;
- JWTs;
- cookies;
- conteúdo de browser profiles;
- dados pessoais extraídos;
- valores de `.env`.
