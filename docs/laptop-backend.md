# Custom backend

## Custom Backend

Located in [laptop-backend/](../laptop-backend/). A FastAPI app using SQLAlchemy async ORM with `asyncpg`.

Layout: `main.py` (app setup), `db.py` (OpenBao-backed engine), `models.py`, `schemas.py`, `chat_service.py` (LangChain + Milvus), `sessions.py` (signed session cookie, `current_user`), and `routers/auth.py` / `routers/chats.py` / `routers/sso.py`. API only: the chat UI is the separate [laptop-frontend](laptop-frontend.md) app.

Endpoints:
- `GET /health` — health check
- `GET /models` — the `CHAT_MODELS` (default `llama3.2,fast-ai,gemma3:4b`) that are pulled into Ollama, plus the default, for laptop-frontend's model dropdown; signed-in users only (401 otherwise); 502 when Ollama is down
- Sign-in through authentik (`routers/sso.py`): `GET /auth/login` (redirect to authentik, OIDC code flow + PKCE), `GET /auth/callback` (code exchange and userinfo over `AUTHENTIK_INTERNAL_URL`, user matched by email or created, session cookie set), `GET /auth/me`, `POST /auth/logout` (returns authentik's invalidation URL so the browser ends that session too). The callback URL is built from the request's `Host` and must be one of `FRONTEND_ORIGINS`. The OIDC client and the session key are `custom_frontend_oidc_client_id`/`_secret` and `session_secret` in OpenBao's `apps/default/custom-backend` (environment variables as fallback). The session is an HttpOnly, SameSite=Lax cookie signed with HMAC-SHA256, valid 7 days (`SESSION_MAX_AGE_SECONDS`).
- Users & password auth (`routers/auth.py`, older and not used by laptop-frontend; none of these sign you in for the chat endpoints). **Off unless `LEGACY_PASSWORD_AUTH=true`** (404 otherwise), because none of these routes checks who is calling: anyone who could reach the backend could list the users' emails or register accounts (which sends email from the SMTP account). Every other route needs a sign-in, except `/health` and the steps of signing in; `tests/backend/test_route_security.py` fails for a route that answers without one. `/docs`, `/redoc` and `/openapi.json` are off unless `API_DOCS=true`. The routes: `POST /users` (register), `GET /users`, `POST /users/verify`, `POST /users/deactivate`, `POST /users/reactivate`, `POST /login`, `POST /mfa/enable`, `POST /mfa/disable`, `POST /mfa/verify-otp`, `POST /password/change`, `POST /password/forgot`, `POST /password/reset`
- Chats & RAG (`routers/chats.py`, all need the session; the user comes from it, never from the request body, and someone else's chat is a 404): `GET /chats` (your chats, most recently used first; a chat still called "New Chat" is renamed after its first question), `POST /chats`, `GET /chats/{chat_id}/messages`, `POST /chats/{chat_id}/messages`, `POST /chats/{chat_id}/documents` (ingest up to 5 documents per request into Milvus)
- Documents: `POST /chats/{chat_id}/files` (multipart `files`, up to 5, 10 MB each; text from PDF via pypdf, .docx via python-docx, or text files, `file_text.py`; pictures (.png/.jpg/.jpeg/.webp/.gif) are read in the background task by Tesseract OCR (installed in the image, English) plus a description from the vision model `IMAGE_MODEL` (default `gemma3:4b`, ~30–50 s on CPU; the prompt asks it to copy labels exactly and not guess versions), stored together as the document's text, either one alone if the other fails; every file is checked before any is added), `GET /documents` (your own, newest first, without contents, with each file's `sha256`; `?all=true` lists everyone's for any signed-in user, with the owner's name and id — other people's documents come without their chat (`chat_id`, `chat_title`) and without `owner_email`, which only admins get), `GET /documents/{id}/file` (the original, inline; HTML/SVG/XML served as plain text, `nosniff`, CSP `sandbox`; any signed-in user can open a document that is listed, while a deleted one, or one in a deleted chat, is a 404 for everyone but its owner and admins). `DELETE /documents/{id}` (your own, or anyone's for admins, someone else's is a 404; removes its chunks from Milvus first when it's the live copy and re-embeds other live documents with the same name in that chat, since chunks carry only `chat_id` + `source`; 409 while embedding, 502 and nothing deleted if Milvus fails). `DELETE /chats/{id}` (your own; removes the chat's chunks). Both are soft deletes (`deleted_at` on `user_chats`/`chat_documents`, migration `d6f1a8c3e527`): deleted rows are hidden from every list and lookup, `GET /trash` lists your own (documents only when deleted on their own) and first removes for good those deleted more than `TRASH_DAYS` (30) ago, and `POST /chats/{id}/restore` / `POST /documents/{id}/restore` bring them back, re-embedding the stored originals in the background (a document with a newer live version comes back `replaced`; one whose chat is deleted is a 409). `DELETE /trash/chats/{id}` and `DELETE /trash/documents/{id}` remove one of your deleted items for good at once: Milvus first (by `chat_id`, or by `chat_id` + `source` unless a live document in the same chat has that name, since chunks carry only those two), then the rows, with the messages and the stored originals following the chat by `ON DELETE CASCADE`; if Milvus fails it's a 502 and nothing is removed; a live item, or someone else's, is a 404, so only what was deleted first can be removed this way. Both upload routes embed into Milvus and keep the original in `chat_documents` (migration `a7c3e9f2b416`; pasted texts become `Pasted text N.txt`); if Milvus fails, nothing is kept. laptop-frontend's nginx allows 60 MB request bodies.
- Web search (`web_search.py`), per question: the model (`WEB_SEARCH_DECISION_MODEL`, default the default chat model) is asked WEB or NO with temperature 0 and 3 tokens (~1 s on CPU; 10/10 right on a quick check); WEB queries SearXNG (`SEARXNG_URL`, default `http://searxng:8080/search`) and the top `WEB_SEARCH_RESULTS` (5) snippets become numbered sources in the context. The answer returned by `POST /chats/{id}/messages` carries `web_searched` and `web_sources` (not stored). `WEB_SEARCH=always`/`off` skips the decision; any error means no web search. The system prompt also gives today's date.

Run locally without Docker (skips migrations; needs `OPENBAO_ADDR`, `OPENBAO_ROLE_ID` and `OPENBAO_SECRET_ID` exported):

```bash
cd laptop-backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8001
```

### Database schema / migrations

[database/init_db.py](../database/init_db.py) defines the schema (`users`, `user_chats`, `messages`) that [database/alembic/](../database/alembic/) migrations track. `laptop-backend`'s container entrypoint runs `alembic upgrade head` on every start, so no manual step is needed under Docker. To apply migrations from the host instead (uses `INIT_DB_DATABASE_URL` against the mapped port `5433`):

```bash
export $(grep -v '^#' .env | xargs)
cd database && alembic upgrade head
```

## Logging

Set in `.env` (passed through by `devops/docker-compose.yml`), read when laptop-backend starts, so changing one means recreating the service: `docker compose -f devops/docker-compose.yml up -d --no-deps laptop-backend`. Code: `logging_setup.py`.

| Variable | Default | Meaning |
|---|---|---|
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`, for the app and uvicorn; a wrong value falls back to INFO and says so |
| `LOG_FILE` | empty | a path, e.g. `/var/log/laptop-backend/app.log` (the `laptop-backend-logs` volume), written in addition to the console (`docker logs local-dev-backend`); empty = console only; a file that can't be opened falls back to the console and says so |
| `LOG_FILE_MAX_MB` | `10` | size at which the file is rotated |
| `LOG_FILE_BACKUPS` | `5` | rotated files kept (`app.log.1` …) |
| `LOG_REQUEST_TIMING` | `true` | one INFO line per request from laptop-frontend: `POST /chats/<id>/messages -> 201 in 48213 ms` (logger `timing`, path only without the query string, `/health` left out) |

At `WARNING` the per-request and timing lines (INFO) disappear.

## Paid cloud models (admins, or everyone)

Besides the Ollama models in `CHAT_MODELS`, admins (`users.role = 'admin'`) can pick paid OpenRouter models in laptop-frontend's model dropdown, shown as "<name> (paid)". Their ids are `openrouter/<OpenRouter id>`; `CLOUD_MODELS` lists them (default `anthropic/claude-haiku-5.5,anthropic/claude-sonnet-5.5,openai/gpt-5.4-mini`; set `CLOUD_MODELS` in `.env` to change it, then `docker compose -f devops/docker-compose.yml up -d laptop-backend`). The key is `openrouter_api_key` in OpenBao's `apps/default/custom-backend` (`bootstrap.sh` writes it when `OPENROUTER_API_KEY` is set in `.env`; `OPENROUTER_API_KEY` in laptop-backend's environment is the fallback). Without a key no cloud model is offered. `CLOUD_MODELS_FOR=all` in `.env` offers them to every signed-in user instead (keep a credit limit on the key). `/models` lists them only for those users, and sending or regenerating with one is a 403 for anyone else (also for a chat created with a cloud `model_id`). The WEB/NO web-search decision still runs on the local model. To add only the key without re-running all of `bootstrap.sh`:

```bash
bao kv patch apps/default/custom-backend openrouter_api_key="$OPENROUTER_API_KEY"
```

then restart `laptop-backend` (secrets are read at start). See also [cloud-models.md](cloud-models.md).

## Market data

A share or index price question naming a ticker (`BEL`), an index (`Sensex`, `Nifty`) or a company (`Infosys share price`) gets figures from the `market-data` service (`market_data.py`): latest close and a rule-based signal, plus five years of closes for questions about the years ahead. They appear as numbered sources. A price trend or history question gets a short summary (change, highest and lowest close; a year unless a period is named), not every day, with a line graph of up to 12 closes. A question about a past day (`Sensex on 1st Oct`, `yesterday`) gets that day's close and change instead. A plain price question is answered with those figures directly, without the chat model. Forecast and news questions search the web as well, by the company's name, and drop pages about anything else. NSE is assumed unless the question says BSE, NYSE or US. If the service is down or `MARKET_DATA_API_KEY` is empty, the question is handled as before.

Questions naming an organisation (`State Bank of India`, `Tata Sons`) are always searched, without asking the decision model (`web_search.about_organisation`); writing requests that mention one are not.

## Tracing

Each answer is one trace in OpenObserve (**Traces**, service `laptop-backend`): `answer`, with spans for
the documents lookup, market data, the web decision, the search query, each search, page reading and the
model call (token counts, and when the first token arrived). The `answer` span has the internal `user_id`
(`users.id` in Postgres) to filter by person. No name or email is sent. The question is also on the `timing` log line of the
request that asked it (`INFO`, first 500 characters, same `TRACE_TEXT` switch). Unless `TRACE_TEXT=false` (default `true`) the question and the answer
(`response`, first 4000 characters) are on
the `answer` span and the search words on the `search_engine` spans; it covers
everyone and stays in OpenObserve after a chat is deleted. It is on
when `OPENOBSERVE_BASIC_AUTH` is set.

## Moving chats from Open WebUI

`openwebui_import.py` copies Open WebUI's chats and ratings into laptop-backend's tables, matching
users by email. Back up both databases, then, after rebuilding `laptop-backend`:

```bash
run() { docker compose -f devops/docker-compose.yml run --rm --no-deps \
  -v laptop-ai-backend_open-webui-data:/open-webui-data:ro --entrypoint python laptop-backend openwebui_import.py "$@"; }
run          # report only
run --apply
```

Uploaded files become documents of the chats they were attached to; knowledge files and files of no
chat go to a chat named "Files from Open WebUI", and each knowledge collection becomes a Collection.
**Every signed-in user can see these documents**, as with any upload in laptop-frontend, even if they
were private in Open WebUI. The 10 MB upload limit doesn't apply.

A chat keeps the branch Open WebUI shows; other answers and earlier wordings of the last question
become earlier versions. Not copied: attached files, later turns on other branches, empty replies,
and ratings of deleted chats. Running it again adds newer chats and leaves alone any chat used or
deleted in laptop-frontend.
