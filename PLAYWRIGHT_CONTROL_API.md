# Skyvern Playwright Control API

Esta API cria uma browser session do Skyvern e permite controlar o navegador por comandos estilo Playwright via REST. Ela foi criada como um modo paralelo aos workflows do Skyvern: usa a mesma infraestrutura de browser sessions, profiles, proxy e persistencia de profile, mas nao executa um workflow Skyvern.

## Base URL

Local no servidor:

```bash
http://127.0.0.1:8000/v1
```

URL publica:

```bash
https://skyvern.pedroraimundo.com/v1
```

Todos os requests precisam da API key:

```bash
x-api-key: SUA_API_KEY
```

No servidor, a chave pode ser lida assim:

```bash
KEY=$(grep '^VITE_SKYVERN_API_KEY=' /root/skyvern/skyvern-frontend/.env | cut -d= -f2-)
```

## Fluxo Basico

1. Criar uma Playwright session.
2. Executar acoes na session.
3. Fechar a session quando terminar.

Importante: sempre feche a session no final para liberar slot local, fechar Chrome corretamente e persistir alteracoes do profile, quando houver profile.

## Criar Session

Endpoint:

```http
POST /v1/playwright/sessions
```

Exemplo:

```bash
curl -s -X POST https://skyvern.pedroraimundo.com/v1/playwright/sessions \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com",
    "timeout": 5
  }'
```

Resposta:

```json
{
  "playwright_session_id": "pbs_524724646208124226",
  "browser_session_id": "pbs_524724646208124226",
  "organization_id": "o_480479466260475224",
  "browser_profile_id": null,
  "storage_connection_id": "stg_123456",
  "storage_connection_name": "R2 Downloads",
  "browser_address": "http://localhost:9223",
  "app_url": "https://skyvern.pedroraimundo.com/browser-session/pbs_524724646208124226",
  "public_app_url": "https://skyvern.pedroraimundo.com/public/browser-session/pbs_524724646208124226?token=...",
  "current_url": "https://example.com/",
  "title": "Example Domain",
  "started_at": "2026-05-04T00:39:44.665842",
  "completed_at": null,
  "created_at": "2026-05-04T00:39:37.615466",
  "modified_at": "2026-05-04T00:39:44.667912"
}
```

O `playwright_session_id` e o `browser_session_id` sao o mesmo ID (`pbs_...`). Use esse ID nos proximos comandos.

`storage_connection_id` identifica o bucket S3/R2 resolvido para os downloads
da session. A prioridade e:

1. `storage_connection_id` enviado ao criar a session;
2. bucket default do browser profile;
3. bucket default da organizacao;
4. nenhum bucket.

Sem bucket resolvido, as acoes normais continuam funcionando, mas
`action: "download"` retorna `status: "failed"`.

Use `app_url` para abrir o stream visual do browser pela interface publica do Skyvern.

Nao use `browser_address` como link publico. Esse campo e o endereco CDP interno do Chrome usado pelo backend, por exemplo `http://localhost:9223`. Expor CDP publicamente nao e recomendado.

Use `public_app_url` para compartilhar um viewer publico read-only. Esse link nao exige login, nao expoe API key e nao permite controlar o navegador. Quem tiver esse link consegue apenas assistir ao stream enquanto a browser session estiver ativa.

Formato do viewer publico:

```text
https://skyvern.pedroraimundo.com/public/browser-session/{browser_session_id}?token={public_token}
```

Esse token e assinado pelo backend e expira com a browser session. Se a session for fechada ou expirar, o viewer publico para de funcionar.

## Timeout e Cleanup

Toda Playwright session usa o campo `timeout` em minutos. O padrao e `60`.

O timeout e contado a partir do inicio da browser session. Quando a session expira, o backend fecha automaticamente a browser session, libera os recursos locais e persiste o profile se a session tiver sido criada com `browser_profile_id`.

Atividade na session nao renova o timeout automaticamente. Se precisar manter uma session por mais tempo, crie a session com um `timeout` maior, ate o limite atual de `1440` minutos.

## Criar Session com Profile

Endpoint:

```http
POST /v1/browser_profiles/{profile_id}/playwright_sessions
```

Exemplo:

```bash
PROFILE_ID="bp_123456"

curl -s -X POST "https://skyvern.pedroraimundo.com/v1/browser_profiles/$PROFILE_ID/playwright_sessions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://instagram.com",
    "timeout": 30
  }'
```

Comportamento:

- Se o profile tiver `proxy_url` default, a session usa esse proxy.
- Se o request passar `proxy_url`, o proxy do request sobrescreve o default do profile.
- Ao fechar a session, as alteracoes do navegador sao persistidas de volta no profile.
- Se o profile tiver bucket default, a session usa esse bucket, exceto quando
  o request enviar outro `storage_connection_id`.

## Criar Session com Proxy Manual

Endpoint:

```http
POST /v1/playwright/sessions
```

Exemplo:

```bash
curl -s -X POST https://skyvern.pedroraimundo.com/v1/playwright/sessions \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com",
    "timeout": 30,
    "proxy_url": "http://user:password@host:port"
  }'
```

Prioridade de proxy:

1. `proxy_url` passado no request.
2. `proxy_url` default do profile, se a session foi criada com profile.
3. Proxy padrao/configurado do ambiente, se aplicavel.

## Executar Acao

Endpoint:

```http
POST /v1/playwright/sessions/{playwright_session_id}/actions
```

Formato geral:

```json
{
  "action": "goto",
  "timeout_ms": 30000
}
```

### Abrir URL

```bash
SESSION_ID="pbs_524724646208124226"

curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "goto",
    "url": "https://example.com",
    "timeout_ms": 30000
  }'
```

### Clicar por Selector

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "click",
    "selector": "button[type=\"submit\"]",
    "timeout_ms": 30000
  }'
```

### Clicar por Coordenada

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "mouse_click",
    "x": 500,
    "y": 300,
    "button": "left",
    "click_count": 1
  }'
```

### Preencher Campo

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "fill",
    "selector": "input[name=\"email\"]",
    "text": "email@example.com",
    "timeout_ms": 30000
  }'
```

### Digitar Texto

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "type",
    "selector": "textarea",
    "text": "Texto para digitar"
  }'
```

### Pressionar Tecla

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "press",
    "key": "Enter"
  }'
```

### Scroll

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "scroll",
    "delta_y": 800
  }'
```

### Esperar Selector

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "wait_for_selector",
    "selector": "main",
    "timeout_ms": 30000
  }'
```

### Esperar Tempo

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "wait",
    "wait_seconds": 3
  }'
```

### Executar JavaScript

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "evaluate",
    "expression": "() => document.title"
  }'
```

### Baixar arquivo para S3/R2

Use `download` no lugar de `click` quando o elemento deve iniciar um download.
O backend registra a espera antes de clicar, aguarda o arquivo, envia ao bucket
da session e devolve uma URL GET assinada.

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "download",
    "selector": "button[data-testid=\"export\"]",
    "timeout_ms": 120000
  }'
```

Tambem aceita `x` e `y` no lugar de `selector`. `filename` pode sobrescrever o
nome sugerido pelo browser.

Resposta:

```json
{
  "action": "download",
  "status": "success",
  "current_url": "https://example.com/reports",
  "title": "Reports",
  "download_url": "https://...r2.cloudflarestorage.com/...?X-Amz-Signature=...",
  "result": {
    "download_id": "dl_123456",
    "browser_session_id": "pbs_123456",
    "storage_connection_id": "stg_123456",
    "filename": "report.zip",
    "content_type": "application/zip",
    "size_bytes": 8421032,
    "sha256": "...",
    "status": "ready",
    "download_url": "https://...r2.cloudflarestorage.com/...?X-Amz-Signature=...",
    "expires_at": "2026-07-27T18:30:00Z",
    "created_at": "2026-07-27T18:15:00Z",
    "completed_at": "2026-07-27T18:15:03Z"
  },
  "error": null
}
```

A URL aparece no campo de conveniencia `download_url` no nivel superior e
tambem em `result.download_url`. Ela e um bearer token temporario. Nao a
registre em logs nem a compartilhe alem do destinatario esperado.

O backend usa o arquivo concluido retornado por `download.path()` quando
disponivel e valida o tamanho local e remoto. Arquivos vazios ou uploads cujo
tamanho nao coincide nao recebem status `ready`.

Para listar downloads sem gerar novas URLs:

```http
GET /v1/playwright/sessions/{session_id}/downloads
```

Para gerar uma URL nova depois que a anterior expirar:

```http
POST /v1/playwright/sessions/{session_id}/downloads/{download_id}/signed-url
```

Esses endpoints continuam disponiveis depois que o browser e fechado, desde
que a conexao de storage e o objeto continuem existentes.

## Snapshot da Pagina

Endpoint:

```http
GET /v1/playwright/sessions/{playwright_session_id}/snapshot
```

Exemplo:

```bash
curl -s "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/snapshot" \
  -H "x-api-key: $KEY"
```

O snapshot retorna:

- URL atual.
- Titulo da pagina.
- Texto visivel do body.
- Lista dos principais elementos interativos visiveis, com selector aproximado e coordenadas.

Tambem pode ser chamado via `/actions`:

```json
{
  "action": "snapshot"
}
```

## Screenshot

Endpoint:

```http
GET /v1/playwright/sessions/{playwright_session_id}/screenshot
```

Exemplo:

```bash
curl -s "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/screenshot" \
  -H "x-api-key: $KEY"
```

O resultado retorna `screenshot_base64` em PNG.

Tambem pode ser chamado via `/actions`:

```json
{
  "action": "screenshot",
  "full_page": true
}
```

## Extract JSON Estruturado

Use `action: "extract"` para extrair dados da pagina atual em JSON. A extracao usa o browser ja aberto, entao funciona com profile logado, cookies, proxy e conteudo carregado por interacao.

### Extract sem paginacao

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "extract",
    "instructions": "Extraia o titulo e os links principais da pagina",
    "schema": {
      "type": "object",
      "properties": {
        "title": { "type": "string" },
        "links": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "text": { "type": "string" },
              "url": { "type": "string" }
            }
          }
        }
      }
    },
    "pagination": {
      "mode": "none"
    },
    "timeout_ms": 120000
  }'
```

### Extract com modo auto

O modo `auto` tenta escolher deterministicamente entre `click`, `scroll` e `none`. Ele procura controles em ingles e portugues como `Next`, `Load more`, `Show more`, `Proximo`, `Seguinte`, `Ver mais`, `Carregar mais` e tambem `rel="next"`. Se nao encontrar controle de proxima pagina, mas a pagina for rolavel, usa `scroll`.

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "extract",
    "instructions": "Extraia os posts carregados do perfil",
    "schema": {
      "type": "object",
      "properties": {
        "posts": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "caption": { "type": "string" },
              "post_url": { "type": "string" },
              "image_url": { "type": "string" },
              "published_at": { "type": "string" }
            }
          }
        }
      }
    },
    "selector": "article",
    "pagination": {
      "mode": "auto",
      "max_steps": 5,
      "wait_ms": 1500,
      "item_selector": "article",
      "dedupe_by": "post_url",
      "stop_when_no_new_items": true
    },
    "timeout_ms": 180000
  }'
```

### Extract com scroll

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "extract",
    "instructions": "Extraia produtos listados na pagina",
    "schema": {
      "type": "object",
      "properties": {
        "products": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "name": { "type": "string" },
              "price": { "type": "string" },
              "url": { "type": "string" }
            }
          }
        }
      }
    },
    "pagination": {
      "mode": "scroll",
      "max_steps": 8,
      "wait_ms": 1500,
      "item_selector": ".product-card",
      "stop_when_no_new_items": true
    },
    "timeout_ms": 180000
  }'
```

### Extract com click pagination

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "extract",
    "instructions": "Extraia produtos de todas as paginas visitadas",
    "schema": {
      "type": "object",
      "properties": {
        "products": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "name": { "type": "string" },
              "price": { "type": "string" },
              "url": { "type": "string" }
            }
          }
        }
      }
    },
    "pagination": {
      "mode": "click",
      "next_selector": "a[aria-label=\"Next\"]",
      "max_steps": 5,
      "wait_ms": 2000,
      "item_selector": ".product-card",
      "stop_when_no_new_items": true
    },
    "timeout_ms": 180000
  }'
```

Resposta de extract:

```json
{
  "action": "extract",
  "status": "success",
  "current_url": "https://example.com/",
  "title": "Example Domain",
  "result": {
    "data": {},
    "pagination": {
      "requested_mode": "auto",
      "resolved_mode": "scroll",
      "steps_attempted": 5,
      "pages_collected": 6,
      "items_seen": 42,
      "stopped_reason": "no_new_items"
    }
  },
  "error": null
}
```

## Consultar Session

Endpoint:

```http
GET /v1/playwright/sessions/{playwright_session_id}
```

Exemplo:

```bash
curl -s "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID" \
  -H "x-api-key: $KEY"
```

## Fechar Session

Endpoint:

```http
POST /v1/playwright/sessions/{playwright_session_id}/close
```

Exemplo:

```bash
curl -s -X POST "https://skyvern.pedroraimundo.com/v1/playwright/sessions/$SESSION_ID/close" \
  -H "x-api-key: $KEY"
```

Ao fechar:

- O browser e fechado.
- O slot local e liberado.
- Se a session usou profile, cookies/storage/estado sao persistidos de volta no profile.
- A session fica marcada como fechada e nao pode mais receber acoes.

## Campos de CreatePlaywrightSessionRequest

```json
{
  "browser_profile_id": "bp_123456",
  "storage_connection_id": "stg_123456",
  "timeout": 60,
  "proxy_location": null,
  "proxy_url": "http://user:password@host:port",
  "url": "https://example.com",
  "extensions": null
}
```

Campos:

- `browser_profile_id`: profile opcional para iniciar o browser com cookies/storage persistidos.
- `storage_connection_id`: bucket S3/R2 opcional; sobrescreve defaults do
  profile e da organizacao.
- `timeout`: timeout da session em minutos. Minimo 5, maximo 1440.
- `proxy_location`: localizacao do proxy gerenciado, se usado.
- `proxy_url`: proxy manual. Sobrescreve proxy default do profile.
- `url`: URL inicial opcional.
- `extensions`: extensoes de browser, se necessario.

## Campos de PlaywrightActionRequest

```json
{
  "action": "goto",
  "url": "https://example.com",
  "selector": "input[name=\"email\"]",
  "text": "texto",
  "key": "Enter",
  "expression": "() => document.title",
  "arg": null,
  "x": 100,
  "y": 200,
  "delta_x": 0,
  "delta_y": 800,
  "button": "left",
  "click_count": 1,
  "timeout_ms": 30000,
  "wait_seconds": 1,
  "full_page": true,
  "filename": "report.zip",
  "instructions": "Extraia produtos da pagina",
  "schema": {
    "type": "object",
    "properties": {}
  },
  "pagination": {
    "mode": "auto",
    "max_steps": 5,
    "wait_ms": 1500,
    "item_selector": ".card",
    "next_selector": "a[aria-label=\"Next\"]",
    "dedupe_by": "url",
    "stop_when_no_new_items": true,
    "scroll_x": 0,
    "scroll_y": 800
  }
}
```

Acoes suportadas:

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

## Conexoes S3/R2

A UI possui a pagina `Buckets`, usada para conectar buckets existentes. O
backend nao cria o bucket remoto nem solicita credenciais administrativas.

Endpoints:

| Metodo | Endpoint | Finalidade |
| --- | --- | --- |
| `POST` | `/v1/storage_connections` | Conectar bucket |
| `GET` | `/v1/storage_connections` | Listar conexoes |
| `GET` | `/v1/storage_connections/{id}` | Consultar conexao |
| `PATCH` | `/v1/storage_connections/{id}` | Atualizar conexao |
| `DELETE` | `/v1/storage_connections/{id}` | Remover conexao sem referencias |
| `POST` | `/v1/storage_connections/{id}/test` | Testar acesso ao bucket |

Exemplo Cloudflare R2:

```json
{
  "name": "R2 Downloads",
  "provider": "cloudflare_r2",
  "bucket_name": "skyvern-downloads",
  "endpoint_url": "https://ACCOUNT_ID.r2.cloudflarestorage.com",
  "region": "auto",
  "key_prefix": "skyvern",
  "access_key_id": "ACCESS_KEY_ID",
  "secret_access_key": "SECRET_ACCESS_KEY",
  "presigned_url_ttl_seconds": 900,
  "is_default": true
}
```

O secret e write-only, cifrado antes de ser persistido e redigido pelo request
logger. As respostas retornam apenas uma dica mascarada do Access Key ID.

Objetos de downloads usam a estrutura:

```text
{key_prefix}/playwright/{organization_id}/{browser_session_id}/{download_id}/{filename}
```

## Contrato recomendado para MCP

O adaptador MCP externo deve expor uma ferramenta especifica, por exemplo
`playwright_download`, e chamar `action: "download"`. Nao deve executar
`click` antes.

Descricao recomendada:

> Clica em um elemento que deve iniciar um download, espera o arquivo,
> envia-o ao bucket configurado na sessao e retorna uma URL temporaria. Use no
> lugar de click quando a intencao for baixar, exportar ou salvar um arquivo.

Inputs:

- `session_id`
- `selector` ou `x`/`y`
- `timeout_ms` opcional
- `filename` opcional

O MCP deve devolver `download_url` ao agente sem baixar nem converter o arquivo
para base64. Adaptadores anteriores podem usar `result.download_url` como
fallback; ambos os campos contem a mesma URL.

## Resposta de Action

Sucesso:

```json
{
  "action": "goto",
  "status": "success",
  "current_url": "https://example.com/",
  "title": "Example Domain",
  "result": {
    "status": 200,
    "url": "https://example.com/"
  },
  "screenshot_base64": null,
  "snapshot": null,
  "error": null
}
```

Falha:

```json
{
  "action": "click",
  "status": "failed",
  "current_url": "https://example.com/",
  "title": "Example Domain",
  "result": null,
  "screenshot_base64": null,
  "snapshot": null,
  "error": "Timeout 30000ms exceeded"
}
```

Observacao: erros de acao retornam `status: "failed"` no corpo da resposta. Isso permite ao cliente decidir se tenta novamente, tira screenshot, pega snapshot ou fecha a session.

## Exemplo Completo

```bash
KEY=$(grep '^VITE_SKYVERN_API_KEY=' /root/skyvern/skyvern-frontend/.env | cut -d= -f2-)
BASE_URL="https://skyvern.pedroraimundo.com/v1"

CREATE_RESPONSE=$(curl -s -X POST "$BASE_URL/playwright/sessions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com","timeout":5}')

echo "$CREATE_RESPONSE"

SESSION_ID=$(python3 - <<PY
import json
data = json.loads('''$CREATE_RESPONSE''')
print(data["playwright_session_id"])
PY
)

curl -s -X POST "$BASE_URL/playwright/sessions/$SESSION_ID/actions" \
  -H "x-api-key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"action":"snapshot"}'

curl -s -X POST "$BASE_URL/playwright/sessions/$SESSION_ID/close" \
  -H "x-api-key: $KEY"
```

## Notas Operacionais

- Esta API nao substitui workflows do Skyvern. Ela serve para automacao direta do browser.
- A session usa os mesmos slots locais das browser sessions comuns.
- Se criar muitas sessions sem fechar, os slots podem acabar.
- Para profile, sempre feche a session para persistir alteracoes.
- Para automacao por IA, o fluxo recomendado e alternar `snapshot`, uma acao, `snapshot` novamente, e assim por diante.
- A API ainda nao expoe um endpoint MCP nativo. O modo atual e REST.
- A ferramenta MCP que encapsula `download` pertence ao adaptador MCP externo;
  ela nao esta implementada pelo MCP oficial `skyvern run mcp`.
