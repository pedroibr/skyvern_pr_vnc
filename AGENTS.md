# Skyvern Agent Guide

## Mandatory startup context

Before analyzing, changing, testing, or deploying this repository:

1. Read this file completely.
2. Read `/root/skyvern/SPEC.md` completely.
3. Run `git status --short --branch`.
4. Preserve all existing user changes.
5. Verify volatile runtime facts instead of relying only on the SPEC snapshot.

`SPEC.md` is the persistent architecture and operations reference for this
custom Skyvern fork. Update it whenever a change affects architecture,
endpoints, MCP capabilities, session/profile lifecycle, security assumptions,
database schema, or deployment.

## Repository identity

- Root: `/root/skyvern`
- Remote: `https://github.com/pedroibr/skyvern_pr_vnc.git`
- Primary branch: `main`
- Backend: Python/FastAPI/Playwright
- Frontend: React/TypeScript/Vite
- Database: PostgreSQL/Alembic
- Runtime: Docker Compose

Do not assume the local remote-tracking ref is current. Use `git ls-remote`
when the latest GitHub state matters.

## Critical architecture boundary

This repository contains three related but distinct systems:

1. The traditional Skyvern task/workflow agent.
2. The official stdio MCP server, currently centered on
   `skyvern_run_task(prompt, url)`.
3. A custom REST Playwright control API under `/v1/playwright/...`.

Do not describe the custom Playwright API as a native MCP implementation. In
the current architecture, it is REST. No MCP tools wrapping its session,
snapshot, action, extract, or close endpoints are versioned here.

Relevant files:

- `skyvern/cli/run_commands.py`: official MCP tool.
- `skyvern/forge/sdk/routes/playwright_sessions.py`: REST routes.
- `skyvern/schemas/playwright_sessions.py`: REST request/response schemas.
- `skyvern/services/playwright_session_service.py`: control service.
- `PLAYWRIGHT_CONTROL_API.md`: public usage documentation.
- `skyvern/forge/sdk/routes/storage_connections.py`: S3/R2 connection routes.
- `skyvern/services/storage_connection_service.py`: dynamic bucket and download
  service.

## Project structure

- `skyvern/cli`: CLI, setup, run commands, official MCP.
- `skyvern/client`: client implementations and generated types.
- `skyvern/forge`: FastAPI app, routes, agents, workflows, persistence.
- `skyvern/library`: embedded/library interfaces.
- `skyvern/schemas`: shared Pydantic models.
- `skyvern/services`: business services.
- `skyvern/webeye`: Playwright browser engine and browser lifecycle.
- `skyvern-frontend`: React frontend.
- `integrations`: third-party integrations and documentation.
- `alembic`: database migrations.
- `scripts`: deployment and VNC helpers.

## Change guardrails

### Playwright control API

When changing an action or endpoint, review all of:

- Pydantic schema;
- FastAPI route;
- service implementation;
- authentication and organization isolation;
- timeout and cleanup behavior;
- profile and proxy propagation;
- `PLAYWRIGHT_CONTROL_API.md`;
- OpenAPI output;
- focused tests;
- `SPEC.md`.

Action failures currently use `status: "failed"` in the response body and may
still use HTTP 200. Preserve this contract unless the requested change
explicitly includes a breaking API revision.

### Browser profiles

Profiles are Chromium user-data archives, not simple metadata. Changes can
affect cookies, authenticated sessions, local storage, proxy defaults and
OpenRouter defaults.

Always reason about:

- copying and excluding Chromium lock files;
- persistence on normal close;
- behavior during process/container failure;
- two sessions using the same profile;
- local and cloud storage implementations;
- secret handling;
- migrations and backward compatibility.

Do not inspect or expose the contents of real browser profiles unless the user
explicitly requests it and it is necessary.

### S3/R2 connections and downloads

Storage connections are organization-scoped and distinct from the global
`app.STORAGE` used by traditional artifacts. Preserve that boundary.

When changing this area, review:

- write-only credential handling and request-log redaction;
- encryption key configuration and ciphertext compatibility;
- organization ownership for connections, sessions and downloads;
- session/profile/default precedence;
- `page.expect_download()` ordering;
- temporary-file cleanup after upload;
- object-key and filename sanitization;
- signed URL TTL and accidental URL logging;
- endpoint validation and SSRF implications;
- migration downgrade behavior;
- `PLAYWRIGHT_CONTROL_API.md` and `SPEC.md`.

Do not persist signed URLs. Generate them on demand.

### Sessions and VNC

Local persistent sessions consume a finite display/CDP/VNC/WebSocket slot.
Closing a session releases the slot and persists profile changes.

Restarting the backend can terminate in-memory browser state and active
sessions. Before a deployment or restart:

- check active services and sessions;
- tell the user about expected interruption when material;
- preserve PostgreSQL, browser profile and artifact volumes;
- verify health after recreation.

The public viewer must remain read-only at the backend, not merely through a
frontend overlay.

### Database

Any persisted field change must review:

- SQLAlchemy models;
- Alembic migration chain;
- AgentDB methods;
- Pydantic/API schemas;
- generated client types where applicable;
- frontend types and forms;
- downgrade behavior.

Never edit an already-applied migration merely to change current behavior.
Create a new migration.

## Security rules

- Never print, quote, document or commit credentials from `.env`,
  `docker-compose.yml`, profiles, proxy URLs, logs or database rows.
- The compose file is known to contain versioned proxy credentials. Treat them
  as compromised and redact them in all output.
- Do not add secrets to `SPEC.md`, `AGENTS.md`, tests or examples.
- Prefer environment variables or a secret manager for new credentials.
- API keys stored on models must be excluded from response serialization and
  request logging.
- Treat public viewer tokens as bearer credentials.
- Treat presigned download URLs as bearer credentials.
- Treat exposed CDP access as full browser control.
- Validate organization ownership for every session/profile operation.
- Avoid returning raw internal exceptions when introducing new APIs.

## Files and generated/runtime data

The following directories can contain large or sensitive runtime data:

- `artifacts/`
- `har/`
- `videos/`
- `log/`
- `browser_sessions/`
- `postgres-data/`

Do not delete, rewrite, recursively scan, or include them in build/debug output
without a specific reason. Never remove them to solve disk pressure without
explicit user authorization.

Use `rg`/`git grep` against tracked source whenever possible.

## Coding conventions

### Python

- Support Python 3.11 through the versions declared in `pyproject.toml`.
- Use type hints and absolute imports.
- Use `async`/`await` for I/O.
- Use context managers and `finally` for resource cleanup.
- Prefer specific exceptions and structured logs.
- Do not put secrets or large page content in logs.
- Follow the Ruff configuration; line length is 120.
- Add Google-style docstrings to new public APIs where useful.
- Use `snake_case` for functions/variables and `PascalCase` for classes.

### TypeScript/React

- Preserve the existing React Query, Zustand and component patterns.
- Keep API types synchronized with backend schemas.
- Run TypeScript checking through the frontend build.
- Use the existing lint and formatting configuration.

### General

- Keep changes focused and preserve unrelated user edits.
- Reuse existing service, schema and storage abstractions.
- Avoid duplicating browser/session lifecycle logic.
- Add comments for non-obvious constraints, not line-by-line narration.
- Do not silently change API compatibility.

## Validation

Choose checks proportional to the change.

Backend examples:

```bash
ruff check skyvern tests
mypy skyvern
pytest tests/
pre-commit run --all-files
```

Frontend examples:

```bash
cd skyvern-frontend
npm run lint
npm run test
npm run build
```

For the Playwright API, add focused tests around:

- authentication and organization isolation;
- session creation/close;
- action dispatch and validation;
- failure response contract;
- timeout cleanup;
- profile/proxy inheritance;
- extraction pagination;
- public viewer authorization.

Report what was run, what passed, and what was not run.

## Docker and deployment

Before a Docker build:

```bash
df -h /
docker system df
docker compose ps
```

Full backend builds require several gigabytes. Do not infer the deployed
version only from image timestamps: a prior image was built from uncommitted
working-tree code and later matched the resulting commit. Compare the changed
file checksums inside the image/container when necessary.

Normal backend deployment:

```bash
docker compose build skyvern
docker compose up -d skyvern
docker compose ps skyvern
```

Do not prune volumes. Cache pruning is acceptable when needed, but preserve
active images and containers. Do not delete artifacts or HAR data without
approval.

The backend may not expose `/health`. Use Docker health status and
`/openapi.json` for read-only validation.

## Git and documentation

- Do not create, amend, push, merge, rebase or reset commits unless requested.
- Never use destructive reset/checkout operations on user work.
- Verify exact remote state before claiming a commit is pending or deployed.
- Keep `PLAYWRIGHT_CONTROL_API.md` aligned with the REST API.
- Keep `SPEC.md` aligned with the actual project.
- When a material capability is added, update the "what exists" and
  "what does not exist" sections in `SPEC.md`.

## Commit and PR conventions

Preferred branches:

- `feature/descriptive-name`
- `fix/issue-description`
- `chore/descriptive-name`

Commit messages should identify the component and action clearly. PRs should
describe behavior, tests, migrations, compatibility and operational impact.
