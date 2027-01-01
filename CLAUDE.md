# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

A personal laptop AI dev stack for family/friends, orchestrated via `devops/docker-compose.yml`: PostgreSQL, Ollama, Open WebUI, Milvus (with etcd + MinIO), OpenObserve (Grafana LGTM and Passbolt are opt-in profiles), OpenBao (secrets), authentik (SSO + TOTP) and a custom FastAPI backend + React frontend.

## Read before you change something

The details (design decisions, past failures, things to re-test) are in `docs/internals/`. Read the matching file **before** editing or diagnosing that area. New detail goes there, not here; how-to text for people goes in the other `docs/` files, and `README.md` stays short.

| Area | Code | Read |
|---|---|---|
| Backend API, chat/RAG, DB schema | `laptop-backend/`, `database/` | `docs/internals/backend.md` |
| Custom chat UI, its sign-in, documents | `laptop-frontend/` | `docs/internals/frontend.md` |
| Compose, OpenObserve, alerts, log shippers | `devops/docker-compose.yml`, `devops/openobserve/`, `devops/otel-collector/` | `docs/internals/observability.md` |
| Open WebUI settings, answer quality, web search, `loader.js` | `devops/open-webui/`, `devops/searxng/` | `docs/internals/open-webui.md` |
| Open WebUI Functions and their `fn_*` tables | `devops/open-webui/functions/`, `migrations/` | `docs/internals/open-webui-functions.md` |
| authentik, Caddy, SSO status script | `authentik/`, `devops/caddy/` | `docs/internals/auth.md` (public access plan: `docs/internals/cloudflare-tunnel.md`) |
| OpenBao | `openbao/` | `docs/internals/openbao.md` |
| opencode, Attu, Milvus, Passbolt | `devops/opencode/`, `milvus/` | `docs/internals/services.md` |
| Tests, docs layout, deleted branches | `tests/`, `.github/` | `docs/internals/repo.md` |
| Environment variables | `.env`, `.env.example` | `docs/internals/configuration.md` |

## Rules

- **Never stop, restart or recreate the `ollama` container**; only the user decides that. It must not join `opencode-net`. Use `--no-deps` when recreating another service.
- Single-file bind mounts (Caddyfile, collector YAML, SearXNG `settings.yml`, `loader.js`) need the service recreated to pick up edits.
- Don't pass `--project-directory .` to compose: paths in the compose file are relative to `devops/`.
- Open WebUI settings saved in its DB override compose env. Tuned settings are code: `devops/open-webui/settings.py` + `settings.yaml` (`export`/`diff`/`apply`).
- Function code lives in Open WebUI's DB: re-import after editing the file. Many use internals, so re-test them when bumping the pinned image (and `loader.js` too).
- Keep `AUDIT_LOG_LEVEL=METADATA` (`REQUEST` logs sign-in passwords). Don't mount `caddy-data` into `open-webui` (it holds the CA key).
- Keep paid cloud models Private.
- Don't add the `lgtm` profile service back to `open-webui`'s `depends_on`.
- Never open an authentik invite URL to check it: that deletes a single-use invite.
- Schema changes go through Alembic: `database/alembic/` for the backend, `devops/open-webui/migrations/` for `fn_*` tables.
- Keep in sync by hand: embedding prefixes (`chat_service.py` ↔ `open-webui` env), password rules (`password-policy.yaml` ↔ `PASSWORD_VALIDATION_REGEX_PATTERN`), `max_answers` ↔ `MAX_ANSWERS` in `loader.js`, the reset-token format (Password Expiry ↔ Password Reset), OIDC redirect URIs (blueprints ↔ app config).
- Secrets come from environment variables, never hardcoded. After rotating one in `.env`, re-run `openbao/bootstrap.sh`.
- Tests drop tables: `TEST_DATABASE_URL` must be a database ending in `_test`.

## Known inconsistencies (don't silently "fix" without asking)

- `laptop-backend/models.py` and `database/init_db.py` both declare `UserModel`/`UserChatModel`/`MessageModel` independently (duplicate source of truth) — keep them in sync by hand when changing either.
- Passwords are hashed with `passlib`/`bcrypt` (`pwd_context` in `routers/auth.py`) — not plaintext.
- OpenBao uses file storage with a single unseal key/share (not dev mode, so secrets persist), which means it starts **sealed** after every container restart or host reboot — `laptop-backend` will fail to start until `openbao/auto-unseal.sh` is run. This tradeoff was chosen deliberately for a personal laptop stack; don't "fix" it by switching to dev mode without asking, since that would lose secrets on every restart instead.
- `milvus-init-auth` rotates Milvus's root password on every `docker compose up`, not just the first time (Milvus has no env var to set the initial password, and the container doesn't persist whether it already ran) — it fails harmlessly on subsequent runs since `root`/`Milvus` no longer authenticates once rotated. This is a known no-op-after-first-run rather than a bug to "fix" with added state tracking.

## Conventions observed in this repo

- Every image in `devops/docker-compose.yml` is pinned to an exact version, most as `name:version@sha256:digest` (pinned 2026-10-17 to what was running; openobserve by digest only, since O2 reports no version number) — except `ollama/ollama:latest`, deliberately: changing that line makes the next `up` recreate Ollama, which only the user decides (pin it, 0.34.4 then, when they choose to recreate it). Changing any pinned line recreates that service on the next `up` (OpenBao then needs `auto-unseal.sh`). Bump versions deliberately, one service at a time.
- Async SQLAlchemy (`asyncpg` driver) throughout.
- FastAPI with `ORJSONResponse` as the default response class.
- `laptop-backend` is split into `db.py`/`models.py`/`schemas.py`/`chat_service.py` plus `routers/` (`auth.py`, `chats.py`) — this split happened once the app grew past a single manageable file (auth + chat + RAG). Keep new endpoints in the router matching their domain rather than growing `main.py` again.

## Running things

```bash
docker compose -f devops/docker-compose.yml up -d   # full stack; laptop-backend applies migrations on startup via entrypoint.sh
cd openbao && ./bootstrap.sh           # one-time: init/unseal OpenBao, write secrets, create AppRole (see openbao/README.md)
cd openbao && ./auto-unseal.sh         # after any openbao container restart / host reboot
cd laptop-backend && uvicorn main:app --reload --port 8001   # backend only, skips migrations (needs OPENBAO_ADDR/OPENBAO_ROLE_ID/OPENBAO_SECRET_ID exported)
export $(grep -v '^#' .env | xargs) && cd database && alembic upgrade head   # apply schema to Postgres from the host (uses INIT_DB_DATABASE_URL against the mapped port 5433)
```
