# Backend and database

Notes for working on this area, moved from CLAUDE.md.

- `laptop-backend/main.py` — thin FastAPI app (API only): creates the app, includes `routers/auth.py`, `routers/chats.py` and `routers/sso.py`.
- `laptop-backend/db.py` — fetches Postgres (and other) credentials from OpenBao at import time via AppRole, builds the async SQLAlchemy engine, exposes `get_db()`.
- `laptop-backend/models.py` — SQLAlchemy ORM models (`UserModel`, `UserChatModel`, `MessageModel`), duplicating `database/init_db.py`'s schema.
- `laptop-backend/schemas.py` — all Pydantic request/response schemas.
- `laptop-backend/chat_service.py` — LangChain + Milvus setup: `ChatOllama`-backed RAG chain, the `Milvus` vector store client, and the text splitter used for document ingestion. Embeddings use Ollama's `embeddinggemma` (`EMBEDDING_MODEL`, same model as Open WebUI's `RAG_EMBEDDING_MODEL`) through `PrefixedOllamaEmbeddings`, which adds embeddinggemma's task prefixes (`task: search result | query: ` for queries, `title: none | text: ` for documents; keep in sync with `RAG_EMBEDDING_QUERY_PREFIX`/`RAG_EMBEDDING_CONTENT_PREFIX` on `open-webui`). The Milvus collection is named per model (`custom_backend_docs_<model>`), because vectors from different models aren't comparable even at the same dimension; the old nomic-era `custom_backend_docs` collection is unused. Open WebUI's `rag.embedding_engine`/`rag.embedding_model` are saved DB settings that override the compose env once saved (Admin → Settings → Documents); the prefixes are env-only.
- `laptop-backend/routers/auth.py` — user registration/login/MFA/password endpoints.
- `laptop-backend/routers/chats.py` — `/models` (the installed `CHAT_MODELS` — llama3.2, fast-ai, gemma3:4b by default — for `/ui`'s dropdown; plus paid OpenRouter models `openrouter/<id>` from `CLOUD_MODELS` via `ChatOpenAI` when `openrouter_api_key` is in OpenBao, for `CLOUD_MODELS_FOR` = `admins` (default) or `all`, 403 for anyone else), `/chats`, `/chats/{chat_id}/messages` (GET+POST), and `/chats/{chat_id}/documents` (RAG document ingestion, capped at 5 documents per request), using `chat_service` for the LangChain/Milvus calls.
- `laptop-backend/entrypoint.sh` — container entrypoint: runs `alembic upgrade head` against `database/alembic/` via `resolve_db_url.py`, which resolves the DB URL from OpenBao and execs Alembic with it in `INIT_DB_DATABASE_URL` (never printed, not exported to uvicorn), then execs uvicorn. Runs on every container start.
- `laptop-backend/logging_setup.py` — logging from environment variables, called first in `main.py`: `LOG_LEVEL` (INFO), `LOG_FILE` (optional rotating file next to the console; `laptop-backend-logs` volume at `/var/log/laptop-backend`), `LOG_FILE_MAX_MB`, `LOG_FILE_BACKUPS`; `main.py` also logs one `timing` line per request (`LOG_REQUEST_TIMING`, path only, no query string). See docs/laptop-backend.md.
- `database/init_db.py` — defines the Alembic-tracked schema (`UserModel`, `UserChatModel`, `MessageModel`, duplicating `laptop-backend/models.py`). No longer run directly to create tables; `database/alembic/` migrations (applied by `laptop-backend/entrypoint.sh`) are now the source of schema changes. Still reads `INIT_DB_DATABASE_URL` directly, not via OpenBao — `alembic/env.py` uses the same env var.
- `database/alembic/` — Alembic migrations against `init_db.py`'s models. Build context for `laptop-backend`'s image is the repo root so this directory can be copied into it.
- `database/init-openwebui-db.sh` — Postgres init script (auto-run on first `postgres-db` start only) that creates the separate `open_webui` database.

## Collections and reused answers (2027-01-01)

`routers/collections.py`: collections only list documents; retrieval adds `(chat_id, source)` pairs of the picked ones to the Milvus filter, so nothing is embedded twice. `answer_reuse.py`: `answer_cache` points at a message, never copies it; it is shared by all users, so its key must hold everything that shapes an answer (question, history, documents, model): add to the key anything new that does. Only completed answers are recorded; changing facts, 👎 and edited questions are excluded.

## Market data (2026-12-28)

`market_data.py` picks the MCP tool itself (no model tool calling yet; ROADMAP step 5 still needs evals for that). It uses the MCP SDK's client (`market_data.session()`): one session per question or CSV, because the server counts every HTTP request against 60 a minute. An HTTP error ends the session and surfaces only when it closes, so catch errors around the `async with`, not just around a call. Sources are merged into `web_results`, and `web_searched` is true when only market data was used.

## Guardrails (2027-01-01)

`guardrails.py`: `screen()` runs in `web_search.as_context`, so it covers fresh results, saved `web_pages` and the research agent; document chunks aren't screened. `redact()` runs in the log formatter (tracebacks included), on uvicorn's access-line arguments and in `tracing.add_text`. A new path that puts outside text in a prompt, or text in a log or span some other way, needs the call too.

## Dated events and vague questions (2027-01-02)

`chat_service.DATE_AND_VAGUE_RULES` is in both `RAG_PROMPT` and `SOURCES_ONLY_PROMPT`: an event taken from a source gets its year, and an old one is never presented as current; a news question with no place, event or date is named as vague and answered in general terms with a question back. Seen with "Why airspace is closed?", which came back with an April 2024 closure and no year. A prompt change only: re-check a few vague news questions after a model change. Not covered by a live model run yet, and `tests/backend/test_prompts.py` only checks the wording is in both prompts.

## Publish dates in the Sources list (2027-01-02)

A prompt rule alone didn't make the model write the year of an old event (it had the date in its context and ignored it), so the date is shown by the code: `web_sources` keeps `published` (YYYY-MM-DD) when the search result or the page gave one, `WebSource` leaves the field out of the response when unknown, and `ChatScreen.tsx` prints it in the "Web sources" row and in the copied "Sources:" list. Not stored for answers saved before this change. The pytest case in `test_chats.py` hasn't run (no `TEST_DATABASE_URL` here).

## Ordering web results (2027-01-02)

`web_search.rerank()` orders the up-to-10 candidates of a single-query search, then `with_pages` reads the top ones. First choice: the `reranker` compose service (`BAAI/bge-reranker-large` through text-embeddings-inference, `POST /rerank`, a default service, CPU, `mem_limit` 3g, model cached in `reranker-cache`), which reads the question and each result's title plus first 500 characters of snippet together. If it is down or still downloading the model: cosine similarity of `embeddinggemma` vectors (same prefixes as documents, `chat_service._embeddings`); if that fails too: the old order. Before, the order was SearXNG's (freshest first) after a "mentions every word" filter, so "Boeing" pulled in every Boeing story. Comparisons (`A vs B`, market companies) skip it: their results are interleaved on purpose. Any embedding error keeps the old order. `WEB_SEARCH_RERANK=false` switches it off. The embedding fallback costs one embedding call per search (about 0.9 s measured); the bge-reranker-large latency on this laptop is not measured yet. It scores snippets, not pages, and freshness isn't in the score, so a relevant but old page can now outrank a fresh one. Not evaluated on a set of questions yet; `tests/backend/test_web_rerank.py` hasn't run under pytest (no `TEST_DATABASE_URL` here).

## Citation numbers and login-wall sites (2027-01-02)

`citations.repair()` runs on the model's answer in `_write_answer` (`routers/chats.py`): per sentence, the cited `[n]` moves to the source whose title and text hold the most of the sentence's figures and words (first 5 letters), when that source holds at least half of them and 0.25 more than the cited one. It only moves numbers: nothing is removed, a sentence nobody supports keeps its number, and the words are never touched. Seen: five airline claims cited an Instagram post (login wall, zero text) when [4] held them; a Spirit AeroSystems figure cited a B-52 article. Paraphrased sentences score low, so they are left alone rather than guessed at; a model that cites the wrong source for a paraphrase still gets through.

`web_search.BLOCKED_DOMAINS` (`WEB_SEARCH_BLOCKED_DOMAINS`, comma-separated; default instagram, facebook, fb.com, x.com, twitter, tiktok, linkedin, pinterest) drops results from sites that give a fetcher an empty login page, before they are ranked or read. Other pages that can't be read still keep their snippets (tests rely on that). Only the sentence tests in `tests/backend/test_citations.py` have run (without the database); the end-to-end path hasn't been tried with a live model.
