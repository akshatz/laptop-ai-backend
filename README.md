# Laptop AI Backend

A local AI stack on a personal laptop: Open WebUI as the chat frontend on local Ollama models, with web search through SearXNG and RAG on Milvus; sign-in through authentik with Google Authenticator; a custom FastAPI backend on PostgreSQL; OpenBao and Passbolt for secrets; and OpenObserve for logs and audit trails.

## Architecture

```mermaid
flowchart TB
    browser["Browser<br/>(LAN devices and this laptop)"]

    subgraph edge["HTTPS front · open-webui-proxy (Caddy)"]
        proxy[":8444 redirect to :8012<br/>:9443 authentik<br/>:4443 opencode<br/>:3443 Attu"]
    end

    subgraph identity["Sign-in"]
        authentik["authentik server + worker<br/>SSO + TOTP · forward_auth"]
    end

    subgraph app["Applications"]
        webui["open-webui :8082<br/>+ Functions"]
        frontend["laptop-frontend :8012<br/>React chat UI"]
        backend["laptop-backend :8011<br/>FastAPI · auth, chats"]
        opencode["opencode<br/>(one container per person)"]
        attu["attu :3002<br/>Milvus web UI"]
        marketData["market-data :8013<br/>stock and index prices (MCP)"]
    end

    subgraph ai["Models, search, documents"]
        ollama["ollama<br/>chat models + embeddinggemma"]
        searxng["searxng<br/>web search"]
        docling["docling<br/>OCR for uploads"]
        internet(("Internet"))
    end

    subgraph data["Data"]
        postgres[("postgres-db :5433<br/>app · open_webui · authentik · opencode")]
        milvus["milvus<br/>5 shared collections"]
        milvusDeps["milvus-etcd + milvus-minio"]
    end

    subgraph secrets["Secrets"]
        openbao["openbao :8200"]
        passbolt["passbolt :8443"]
        passboltDb[("passbolt-db<br/>MariaDB")]
    end

    subgraph obs["Observability"]
        shippers["5 OTel Collector shippers<br/>send the logs of Open WebUI (audit, queries),<br/>Ollama, OpenBao (audit), authentik (events),<br/>laptop-backend and laptop-frontend"]
        openobserve["openobserve :5080"]
    end

    browser -- HTTPS --> proxy
    proxy --> webui & authentik
    proxy -- "after sign-in" --> opencode & attu
    proxy -. "forward_auth" .-> authentik

    webui -- OIDC --> authentik
    openbao -- OIDC --> authentik
    webui --> ollama & searxng & docling & milvus & postgres
    searxng --> internet
    marketData --> internet
    opencode --> ollama & searxng
    attu --> milvus
    frontend -- "/api" --> backend
    backend -- OIDC --> authentik
    backend --> ollama & milvus & postgres
    backend -- AppRole --> openbao
    backend -- MCP --> marketData
    authentik --> postgres
    milvus --> milvusDeps
    passbolt --> passboltDb

    webui -. "OTel logs" .-> openobserve
    shippers -. OTLP .-> openobserve
    backend -. traces .-> openobserve
```

All services share the `ai-network` Docker bridge network, orchestrated via [devops/docker-compose.yml](devops/docker-compose.yml). Not drawn: the optional `lgtm` service, the one-shot setup jobs (`milvus-init-auth`, `authentik-db-init`, `open-webui-fn-migrate`, `caddy-ca-export`), and the host's systemd timers (opencode provisioning and idle stop, daily Milvus web search cleanup). Direct plain-HTTP ports (`:8082`, `:8011`, `:8012`, `:3002`) are for this laptop; LAN devices use the HTTPS ports.

## Stack

| Service | Purpose | Port |
|---|---|---|
| `postgres-db` | PostgreSQL 16 (laptop-backend's database plus the `open_webui` and `authentik` databases) | 5433 → 5432 |
| `ollama` | Local LLM inference engine (chat models and the `embeddinggemma` embedding model) | (internal) |
| `open-webui` | Chat UI: Ollama models (plus optional paid cloud models, admin-only, see [docs/cloud-models.md](docs/cloud-models.md)), web search, RAG on Milvus, sign-in through authentik, extended by the Functions in [devops/open-webui/functions/](devops/open-webui/functions/) | 8082 → 8080 |
| `open-webui-proxy` | Caddy HTTPS front for devices on the LAN (cert from Caddy's local CA): 8444 redirects to laptop-frontend (Open WebUI is being retired), authentik on 9443, opencode on 4443 and Attu on 3443 (both behind authentik sign-in) | 8444 → 443, 9443, 4443, 3443 |
| `authentik-server` + `authentik-worker` | SSO with TOTP (Google Authenticator) for Open WebUI, OpenBao and laptop-frontend: one sign-in lasts 7 days and covers every app ([One sign-in for all apps](docs/sso.md#one-sign-in-for-all-apps)); sign-up, invitations, password reset (see [Open WebUI SSO + MFA](docs/sso.md#open-webui-sso--mfa-authentik)) | (through `open-webui-proxy`, 9443) |
| `opencode` | Coding agent with a web UI (the admin's; everyone else gets their own `opencode-u<pk>` container from `provision.py`); stopped when idle (see [opencode](docs/opencode.md#opencode)) | 127.0.0.1:4096; LAN through `open-webui-proxy`, 4443 |
| `docling` | Text extraction with OCR for documents uploaded to Open WebUI (scanned PDFs, images, tables) | (internal, 5001) |
| `searxng` | Self-hosted metasearch engine for Open WebUI's web search | (internal, 8080) |
| `reranker` | `BAAI/bge-reranker-large` (HuggingFace text-embeddings-inference, CPU): `laptop-backend` asks it to order web search results by how well each answers the question; downloads the model (~2 GB) on its first start, and until then the backend falls back to embedding order | (internal, 80) |
| `milvus` + `milvus-etcd` + `milvus-minio` | Vector store for RAG document embeddings; Open WebUI uses five shared collections (multitenancy mode), and web search rows are emptied daily by `milvus/cleanup.py` (see [docs/web-search-and-rag.md](docs/web-search-and-rag.md)) | (internal, 19530) |
| `attu` | Web UI for browsing Milvus (Attu v2.4.12, Apache-2.0; asks for Milvus's root password) | 127.0.0.1:3002; LAN through `open-webui-proxy`, 3443 (akadmin only) |
| `openbao` | Secrets storage (Postgres creds, AppRole broker) | 8200 |
| `passbolt-db` | MariaDB for Passbolt (dedicated, separate from postgres-db), opt-in with it | (internal) |
| `passbolt` | Password manager, opt-in (`--profile passbolt`) | 8443 → 443 |
| `laptop-backend` | FastAPI app: auth, chats, RAG document ingestion, document collections shared across chats, reuse of recent answers; drops lines in web text that address the model and masks personal data in its logs and traces | 8011 → 8000 |
| `laptop-frontend` | React (Vite + TypeScript) chat UI for laptop-backend, a separate app in [laptop-frontend/](laptop-frontend/): sign-in through authentik (same account as Open WebUI), chats, documents, collections; Vite's development server forwards `/api/*` to laptop-backend (see [docs/laptop-frontend.md](docs/laptop-frontend.md)) | 8012 |
| `market-data` | Stock and index prices, history, news and a rule-based signal as an MCP server, built from the separate `market-data-mcp` repository; needs `MARKET_DATA_API_KEY`; `laptop-backend` asks it about share and index prices through the MCP SDK's client | 127.0.0.1:8013 → 8000 |
| `openobserve` | O2 observability platform: logs, audit trails and one trace per laptop-backend answer ([Tracing](docs/laptop-backend.md#tracing); see [Logs in OpenObserve](docs/observability.md#logs-in-openobserve)) | 5080 |
| `openwebui-audit-shipper` | OpenTelemetry Collector shipping Open WebUI's audit log (who did what) and query log to O2 | (internal) |
| `ollama-log-shipper` | OpenTelemetry Collector shipping Ollama's request log (read from its Docker log file) to O2 | (internal) |
| `openbao-audit-shipper` | OpenTelemetry Collector shipping OpenBao's audit log to O2 | (internal) |
| `authentik-events-shipper` | OpenTelemetry Collector shipping authentik's audit events to O2 | 127.0.0.1:24224 (fluentd, from Docker) |
| `app-log-shipper` | OpenTelemetry Collector shipping laptop-backend's log file and laptop-frontend's console output to O2 | 127.0.0.1:24225 (fluentd, from Docker) |
| `lgtm` | Grafana + Loki + Tempo + Mimir. **Optional**: compose profile `lgtm`, not started by default (saves ~0.8 GB RAM); start it with `docker compose -f devops/docker-compose.yml --profile lgtm up -d lgtm` | 3001 (UI), 4317/4318 (OTLP) |
| `milvus-init-auth` | One-shot job that rotates Milvus's default root password | (runs on `up`, then exits) |
| `authentik-db-init` | One-shot job that creates the `authentik` database | (runs on `up`, then exits) |
| `open-webui-fn-migrate` | One-shot job that creates the Functions' `fn_*` tables (see [Function tables](docs/open-webui-functions.md#function-tables)) | (runs on `up`, then exits) |
| `caddy-ca-export` | One-shot job that copies Caddy's public root cert for Open WebUI to trust | (runs on `up`, then exits) |

## Prerequisites

- Docker and Docker Compose
- The `market-data-mcp` repository checked out at `~/Documents/market-data-mcp`, or `MARKET_DATA_PATH` in `.env` pointing at it
- Ollama models already pulled somewhere on the host; point `OLLAMA_MODELS_PATH` in `.env` at that directory (mounted into the `ollama` container)

## Quick start

Copy the example environment file and fill in real values (every variable is explained in [docs/configuration.md](docs/configuration.md)):

```bash
cp .env.example .env
```

Then start the stack:

```bash
docker compose -f devops/docker-compose.yml up -d postgres-db openbao   # bring up the secrets dependency first
cd openbao && ./bootstrap.sh               # one-time: unseal, write secrets, create AppRole (see openbao/README.md)
# copy the OPENBAO_ROLE_ID / OPENBAO_SECRET_ID it prints into .env
docker compose -f devops/docker-compose.yml up -d   # start everything else
```

- From outside home: Tailscale is opt-in through `.env` (free personal plan): either installed on the laptop, or as the `tailscale` compose profile (`COMPOSE_PROFILES=tailscale` plus `TS_AUTHKEY`; use one or the other). Set `TAILSCALE=true` and run `devops/tailscale-host.sh`, which sets `OPEN_WEBUI_HOST` to the Tailscale address (`tailscale ip -4`, a `100.x.y.z`) and prints the steps; `TAILSCALE` unset puts `TAILSCALE_LAN_HOST` back. By hand, that means: set `OPEN_WEBUI_HOST` and recreate `authentik-server authentik-worker open-webui-proxy laptop-backend` with `--no-deps`, and re-apply the `custom-frontend-sso`, `attu-sso` and `opencode-sso` blueprints (`docker exec laptop-authentik-worker ak apply_blueprint /blueprints/custom/<file>.yaml`). The app is then at `http://<tailscale-ip>:8012` for every device signed in to the same Tailscale account, including at home; the LAN address stops working, because sign-in uses one address. Not done yet for OpenBao's sign-in. The address is not written here (public repository).
- Open WebUI is stopped and being retired: `https://<OPEN_WEBUI_HOST>:8444` now redirects to laptop-frontend (`http://<OPEN_WEBUI_HOST>:8012`).
- authentik: https://`OPEN_WEBUI_HOST`:9443/if/admin/ (admin UI), `/if/user/` (a user's own password and authenticators)
- Market data MCP server: http://localhost:8013/mcp, with the header `Authorization: Bearer <MARKET_DATA_API_KEY>`
- OpenObserve: http://localhost:5080 (root login from `.env`)
- Attu (Milvus): http://localhost:3002 on this laptop, or https://`OPEN_WEBUI_HOST`:3443 from the LAN (authentik sign-in as `akadmin`); connect to `milvus:19530` as `root` with `MILVUS_ROOT_PASSWORD`
- Custom backend API: http://localhost:8011 (this laptop only; other devices use the UI on 8012, which proxies `/api/`)
- Custom frontend (React chat UI for the custom backend): http://localhost:8012
- OpenBao UI: http://localhost:8200/ui (sign in as `bao-admin`/`bao-readonly`, or through authentik with method OIDC; the root token in `openbao/keys.json` is for emergencies)
- Passbolt (opt-in: `docker compose -f devops/docker-compose.yml --profile passbolt up -d passbolt`): https://localhost:8443 (self-signed cert; see [PASSBOLT.md](PASSBOLT.md) for one-time admin registration)
- Postgres: `localhost:5433` (credentials from `.env`)
- Grafana: http://localhost:3001, only while the optional `lgtm` service is running

Note: OpenBao starts **sealed** after every container restart or host reboot — run `cd openbao && ./auto-unseal.sh` before `laptop-backend` will be able to start.

## Documentation

- [docs/configuration.md](docs/configuration.md) — every `.env` variable, image versions and upgrades
- [docs/family-guide.md](docs/family-guide.md) — how to use the family chat, written for family members
- [docs/sso.md](docs/sso.md) — authentik sign-in with TOTP: first-time setup, sign-up, invitations, password rules and reset
- [docs/open-webui-functions.md](docs/open-webui-functions.md) — signup verification, password reset and expiry, deleting users, deleted chats, the Functions' tables
- [docs/web-search-and-rag.md](docs/web-search-and-rag.md) — embeddings, web search, answer feedback, KPI dashboard
- [docs/observability.md](docs/observability.md) — logs, audit trails and email alerts in OpenObserve
- [docs/laptop-backend.md](docs/laptop-backend.md) — the FastAPI backend and its database migrations
- [docs/laptop-frontend.md](docs/laptop-frontend.md) — the React chat UI for the backend: running it, developing it
- [docs/opencode.md](docs/opencode.md) — the opencode coding agent
- [docs/cloud-models.md](docs/cloud-models.md) — optional paid models (OpenRouter, OpenAI) in Open WebUI and opencode, and checking what they cost
- [docs/tests.md](docs/tests.md) — the test suite, how to run it, known gaps
- [docs/licenses.md](docs/licenses.md) — the license of every image, model and package, and what needs attention before it is a product
- [openbao/README.md](openbao/README.md) — OpenBao setup, unsealing, logins and backups
- [PASSBOLT.md](PASSBOLT.md) — Passbolt admin registration and use
- [evals/README.md](evals/README.md) — answer-quality evals
- [ROADMAP.md](ROADMAP.md) — what this stack still lacks as an LLM engineering setup, step by step
- [DELETED_BRANCHES.md](DELETED_BRANCHES.md) — branches deleted on GitHub and how to restore one

## License

This is a personal project, built on my own time and equipment. It isn't affiliated with any employer and contains no employer code, data or branding. Released under the MIT license. See [LICENSE](LICENSE).
