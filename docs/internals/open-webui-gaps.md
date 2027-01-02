# What Open WebUI did that laptop-frontend + laptop-backend don't (yet)

Written 2027-01-02, while retiring Open WebUI (see `ROADMAP.md`, "Open WebUI replacement"). Sources: `devops/open-webui/settings.yaml` (what was tuned), `devops/open-webui/functions/` (the Functions), `docs/internals/open-webui-functions.md`, and a read of `laptop-backend/` and `laptop-frontend/src/`.

How sure each line is:

- **Gap**: nothing like it found in the new code. A search that finds nothing is not proof; re-check before building.
- **Different**: the new stack does it, with another value or method.
- **Done**: found in the new code.
- **Not checked**: no opinion yet.

Nothing here has been tested in a browser.

## 1. Search and answer quality (settings that were tuned)

| Open WebUI | New stack | Status |
|---|---|---|
| Hybrid search for documents (BM25 weight 0.5 + vectors) | Vector similarity only, `k=4` (`routers/chats.py`) | **Gap** |
| Reranking of document chunks (top 6 → reranker → top 3) | None for documents | **Gap** |
| Reranking of web results (`RAG_RERANKING_MODEL`) | `reranker` service with `bge-reranker-large` for web results, in PR #196 (not merged when this was written) | **Done** once #196 merges; documents still a gap |
| Web search domain block list: investing.com, youtube.com, timeanddate.com, facebook.com, bseindia.com, mybharat.gov.in, findoc.com, linkedin.com | None on `main`. #196 adds instagram, facebook, fb.com, x.com, twitter.com, tiktok.com, linkedin.com, pinterest.com, which leaves out investing.com, youtube.com, timeanddate.com, bseindia.com, mybharat.gov.in, findoc.com | **Gap** (partly, with #196) |
| Up to 2 search queries per question, each worded differently | One keyword query (`web_search.search_query`) | **Different** |
| 8 web results per search (`web.search.result_count`) | 5 (`WEB_SEARCH_RESULTS`) | **Different** |
| A separate small model for query writing, temperature 0.05 (`task.model.*`) | Same model as the decision step (`WEB_SEARCH_DECISION_MODEL`) | **Different** |
| Chunk size 1000 / overlap 100 | 1000 / 200 (`chat_service.text_splitter`) | **Different** |
| Answer rules (`rag.template`): never fill gaps from memory, copy numbers exactly, cite `[id]` | `RAG_PROMPT` and `SOURCES_ONLY_PROMPT` in `chat_service.py` | **Done** (own wording; not compared line by line) |
| Relevance threshold 0.0 | None | Not a gap: it was off |

## 2. The Functions

| Function | What it did | New stack | Status |
|---|---|---|---|
| `regenerate_limit` | 3 answers per question | `MAX_REGENERATIONS` (default 2) in `routers/chats.py` | **Done** |
| `chat_soft_delete` | Deleted chats restorable | `deleted_at` on chats and documents; Deleted view | **Done** |
| `duplicate_upload_notice` | Same file content detected | sha256 of uploads, duplicates not embedded twice (`models.py`, `routers/chats.py`) | **Done** |
| `password_expiry` | 180-day password expiry | `PASSWORD_MAX_AGE` check on login (`routers/auth.py`) | **Done** |
| `signup_email_verification`, `password_reset` | Email confirmation, forgot password | `/users/verify`, `/password/forgot`, `/password/reset` in `routers/auth.py`; authentik blueprints `self-enrollment`, `password-recovery` | **Done** |
| `photo_router` | Pictures sent to a vision model | OCR plus `gemma3:4b` description (`ROADMAP.md`) | **Done** (per the roadmap; not re-read) |
| `web_search_notice` | "No web results found" line | "Searched the web, nothing found" line | **Done** |
| `kpi_dashboard`, `query_log`'s numbers | Usage counts | "My usage" and KPI page, OpenObserve traces | **Done** for the page; the raw query log file is not kept |
| `feedback_review` | Review of 👍/👎 | Feedback page | **Done** (per the roadmap; not re-read) |
| `chat_history_trim` | The small model was sent only the latest question (`keep_previous_turns=0`), because it answered the previous question in chats that changed topic | The whole chat goes to the model; only replies without a real answer are dropped (`_history`) | **Gap** |
| `query_log` | One JSON line per request (user, model, chat, sources) in a rotated file | Traces to OpenObserve; no per-request log line found | **Gap** or **Different**: check what the traces hold |
| `authentik_user_cleanup` | Deleting a user archived their chats and deleted their authentik user | Nothing found that archives chats or deletes the authentik user | **Gap** |
| `audit_status_code` | Status code in Open WebUI's audit log | The audit shipper still reads Open WebUI's log; the backend has no audit trail of its own | **Gap** |
| `embedding_cache` | Cached embeddings of fetched pages | The backend does not embed fetched pages | Not needed |

## 3. On the roadmap and not built

- Banners, per-user permissions, groups (`ROADMAP.md`, step 9).
- Moving Open WebUI's data across is copied once (`openwebui_import.py`); it has to be run again at the switch.
- Not ported on purpose: Direct Connections and the Functions and filters system.

## 4. Open WebUI features with no match in `laptop-frontend/src`

A search of the frontend source found no mention of these. Whether the family used them is not known.

- Archiving chats (deleting goes to a trash, which is different).
- Folders.
- Banners.
- Voice input and speech.

Not checked: sharing a chat by link, exporting a chat, pinned chats, tags, a prompt library, custom models, memory, notes, channels, image generation, a code interpreter, API keys for users.

## 5. What would matter most

1. **History trimming** (`chat_history_trim`): it fixed wrong answers on a small model. Check it with a chat that changes topic, for example a recipe and then a flight question.
2. **Document retrieval quality**: hybrid search and reranking of chunks, if documents are used for facts.
3. **The full domain block list**: the websites that were blocked for bad or empty results.
4. **Deleting a user** (`authentik_user_cleanup`): today it is manual in two places.
5. **An audit trail** before Open WebUI is switched off, if one is needed.

Remove an item from this file when it is built or decided against.
