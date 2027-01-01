# LLM engineering roadmap

What this stack still lacks as an AI/LLM engineering setup, in the order it makes sense on this laptop (16 GB soldered RAM, CPU only, already swapping). Every step must fit in memory and be measurable with `evals/run.py`. Started 2026-10-03.

| # | Step | Done when | Extra RAM | Status |
|---|---|---|---|---|
| 1 | **Prompts and settings as code** | Open WebUI's tuned settings (answer and search prompts, retrieval settings, model params, Function switches) live in `devops/open-webui/settings.yaml`; `settings.py export/diff/apply` syncs them with the DB; eval runs record which settings version they tested | none | done 2026-10-03 |
| 2 | **Tests in CI** | `pytest` covers laptop-backend endpoints and the Functions' logic (regenerate limit, history trim, query log, feedback review); GitHub Actions runs them on every push | none | done 2026-10-17 (198 tests incl. migrations, configs, settings.py, evals, opencode; found the 2 laptop-backend login bugs, 3 Function email cooldowns that failed after boot, and an unredacted `api_token` path in settings.py) |
| 3 | **Model-graded evals** | Besides the regex checks, each eval answer gets a faithfulness score (every claim supported by its sources) and a retrieval score (the expected fact was in the chunks the model saw) | none locally (judge model to be chosen: local is slow, cloud sees only the public eval questions) | done 2026-12-28 (#137: `evals/run_backend.py`, local judge, first full run; the judge is weak, so read its per-claim verdicts before trusting a score) |
| 4 | **LLM tracing** | Each question's steps (query generation, search, fetch, embedding, rerank, answer) show up as one trace with timings and token counts in OpenObserve, which already accepts traces | small (O2 storage) | built 2026-12-28 for laptop-backend (`tracing.py`; no rerank step there), traces seen in OpenObserve |
| 5 | **Tools and function calling** | A stock and index price tool answers price questions from market data instead of web pages; evals measure how reliably the 3B model calls it | small | measured 2026-12-28 (`evals/run_tools.py`): llama3.2 called it for 12/12 price questions but also for 12/12 other ones, so the text rules in `market_data.py` still decide and their 5 misses are fixed; the model is not wired into the app (`tests/runs/20261228-step5-tool-eval.txt`) |
| 6 | **MCP server** | One MCP server (for example the price tool or OpenObserve log search) usable from Open WebUI and Claude Code | small | partly done 2027-01-01: the market-data server runs and laptop-backend calls it with the MCP SDK's client (the rules still pick the tool); not yet registered in Claude Code, and not set up in Open WebUI, which is being retired; its logs go to OpenObserve (#172) and it serves intraday prices (market-data-mcp #3) |
| 7 | **Agent workflow** | A multi-step research flow in laptop-backend (LangGraph: search → read → check → answer), compared with the plain pipeline on the evals | small | built and measured 2026-12-28 (`research.py`, LangGraph): one run each, 29/33 without (28 as printed: the scorer missed a refusal, since fixed) and 30/33 with it, retrieval 0.94 → 0.89, faithfulness 0.82 → 0.87, median answer 29 s → 32 s; too close to call, so `RESEARCH_AGENT` stays off (`evals/20261228-step7-research-eval.txt`) |
| 8 | **Guardrails** | Web chunks screened for prompt injection before they reach the model; PII kept out of logs; tests for both | small | built 2027-01-01 (`guardrails.py`: pattern matches; web text and saved pages screened, logs and traces masked; documents not screened) |
| 9 | **Model layer** | One LangChain model layer in laptop-backend for every model call (Ollama, optionally a cloud model) with fallbacks and per-request latency and token logs in O2 — replaces the planned LiteLLM gateway (2026-10-04: laptop-backend will be the only app calling models after the Open WebUI replacement, it saves ~200 MB RAM, and LiteLLM 1.82.7/1.82.8 were compromised on PyPI in March 2026) | none | |
| 10 | **Fine-tuning (off this machine)** | A small model LoRA-tuned on a free cloud GPU (Colab or Kaggle) from feedback and eval data, exported to GGUF, run here in Ollama and compared on the evals | none here | |

Not planned on this laptop: serving with vLLM or TGI (needs a GPU), models above about 4B at usable speed, self-hosted Langfuse (its compose setup wants a 16 GB machine of its own).

## Open WebUI replacement (target 15 Dec 2026)

Move the family from Open WebUI to laptop-frontend + laptop-backend, then retire Open WebUI (see [docs/laptop-frontend.md](docs/laptop-frontend.md)). Planned 2026-11-14, weekends only, ~3 h a day; estimates include testing in the browser.

Already in laptop-frontend (2026-11-14, extended 2026-11-15): authentik sign-in, chats and history, model picker (paid models admin-only), web search with sources, sources-only answers for facts, regenerate limit, 👍/👎 and a Feedback page, suggested questions, documents and pictures (OCR + `gemma3:4b` description) attached from the message box, versions across chats, deleting chats and documents, admin views, hideable sidebar; 2026-11-15: documents visible to every signed-in user (All documents, no chat on the cards), 🗑 Deleted for documents with Restore and Delete for good (also from Milvus), a time stamp between messages 30+ minutes apart, a 🕘 Versions page in the sidebar (every file's version timeline), a short message and retry instead of nginx's 502 page when the server is down. An optional compose override (`devops/docker-compose.frontend-dist.yml`) serves a locally built `laptop-frontend/dist`, so a UI change needs `npm run build` instead of an image rebuild. laptop-backend logging is set from `LOG_LEVEL`, `LOG_FILE` and related variables, with one timing line per request (docs/laptop-backend.md).

Added 2026-12-24, outside this table: web search for company and market questions and follow-ups, forecast answers for outlook questions, a chart of the figures in an answer (#121, #122: also column, stacked and multi-column table charts), and progress messages while an answer is prepared.

Also built 2026-12-27, outside this table (#126): web sources stored with each answer; charts built in Python with plotly, savable as PNG; the frontend served by Vite's development server instead of nginx; New chat usable while another chat is being answered. Then (#128): a sidebar dot for answering, unread and failed chats; a chime when an answer arrives while you're elsewhere; ↑/↓ for earlier questions; web search going past news that isn't about the question's subject; charts loading again under Vite. Then (#130): HTML uploads read without tags; web search handles "A vs B" questions item by item; the page asks the server whether a chat is still being answered; sent attachments show on their question. Then (#132): ↑/↓ step through the open chat's questions only; stopped and "couldn't find" replies are left out of the history the model sees. Then (#133): editing a question isn't limited by the regenerate limit; a favicon; suggestions also after a page reload. Browser checks for this work are left until development is finished.

| # | Feature | Estimate | Weekend | Status |
|---|---|---|---|---|
| 1 | **Streaming answers** (send + regenerate, Stop button) | 3–4 h | 15 Nov | done 2026-12-24 (#119); Stop button not yet checked |
| 2 | **Restore deleted chats** (soft delete with `deleted_at` instead of an archive table, restore endpoints, Deleted view) | 2 h | 21–22 Nov | built 2026-12-27: deleted chats are back in the Deleted view with Restore and Delete for good (#126; browser check pending) |
| 3 | **Follow-up suggestions** after each answer | 1–1.5 h | 21–22 Nov | built 2026-12-27, stored with the answer (#126; browser check pending) |
| 4 | **Idle sign-out** after 3 h | 1 h | 21–22 Nov | done 2026-12-24 (#123, `IDLE_SIGNOUT_MINUTES`, default 180) |
| 5 | **"My usage" for everyone, KPI page for admins** | 2–3 h | 28–29 Nov | built 2026-12-28 (#145, under Management in the sidebar; browser check pending) |
| 6 | **Search across chats** (Postgres full-text) | 1.5–2 h | 28–29 Nov | built 2026-12-27 (#130; browser check pending) |
| 7 | **Edit a question and ask again** (earlier answers kept) | 2 h | 5–6 Dec | built 2026-12-27: the latest question can be edited, the old question and answer stay under ‹ › (#132, #133; browser check pending) |
| 8 | **Knowledge shared across chats** (collections picked per chat) | 3–4 h | 5–6 Dec | built 2027-01-01 as Collections (browser check pending); the per-chat picker was then removed from the message box (#177) |
| 9 | **Banners, per-user permissions, groups** | 3–4 h | 12–13 Dec | |
| 10 | **Move existing Open WebUI data across** (chats, feedback) | 2–4 h | 12–13 Dec | copied 2026-12-28 (`openwebui_import.py`: 20 chats, 4 ratings; run again at the switch; browser check pending) |

Steps 1–4 are the core switch (family can move over after 22 Nov); 9–10 may slip past 15 Dec without blocking it. Not ported on purpose: Direct Connections and the Functions/filters system (they extend Open WebUI). Open WebUI keeps running alongside until the switch is done; removing it needs the rewiring listed in the project notes (Caddy :8444, the authentik `open-webui` app, `openwebui-audit-shipper`, `open-webui-fn-migrate`).

### Added 2027-01-01, outside the table

Merged: market-data's logs in OpenObserve (#172); "closing price" and day high/low answered from market data (#173); "will it rise or fall" questions analysed instead of labelled BUY (#174); price charts (1D to 5Y), percent comparison of two or three stocks, and "X vs Y" answered from market data (#175); collection picker removed from the message box, and a "This window" tag in Signed-in users (#177); `:8444` and authentik's root redirecting to laptop-frontend, and the family guide for Tailscale (#179); "A vs B vs C" comparisons looked up by ticker or company name, "bSE" read as BSE, "recommendation for them" follow-ups answered from market data with each stock's signal, follow-ups that look back to the last question naming a stock, and an **Exchange dropdown** above the charts for every exchange market-data serves (#180); the dropdown re-asking the user's own question, and a "not listed on that exchange" answer instead of unrelated web pages (#181); this roadmap (#178, #182); the README's note that this is a personal project independent of any employer (#184).

Done on this laptop, not in git: Tailscale installed and `OPEN_WEBUI_HOST` switched to its address (2027-01-01), so the app works from outside home for devices on the same Tailscale account. Still to do: test from a phone on mobile data, OpenBao's sign-in address, HTTPS for laptop-frontend, 2FA.

Open: the license table `docs/licenses.md`, linked from the README (#185); opt-in `openwebui` profile (#171); backup script (#169); GPU override (#117). Not yet tried in a browser: the Exchange dropdown (#180, #181).

### Before relying on it (production)

1. Backups: scheduled, off the laptop, including authentik, OpenBao and `.env`, with one tested restore.
2. Require 2FA (`AUTHENTIK_MFA_REQUIRED=true`).
3. Private access from outside home: Tailscale is installed and the stack uses its address; still to do: test sign-in from a phone on mobile data, and HTTPS for laptop-frontend.
4. Serve a built frontend instead of Vite's development server.
5. Licenses, if it is to be a product (see `docs/licenses.md`): a licensed price-data provider instead of Yahoo Finance through `yfinance` (personal use only), a decision on Open WebUI, authentik's enterprise features, MinIO and the AGPL services (SearXNG, OpenObserve, Grafana's stack, Passbolt), the Gemma and Llama terms, and a license scanner in CI for the dependencies of dependencies.
6. Whether showing BUY / HOLD / SELL signals to paying users counts as investment advice where they live.

### Known bugs (found by reading #175, not reproduced)

- "X vs Y" with two capitalised words that are not stocks may be looked up as tickers. Names typed in mixed case are now searched by name and only a close match is taken; words typed in capitals are still taken as tickers.
- A "vs" question with no price word and no capitalised ticker ("Tata Motors vs Reliance") is not looked up.
- A bare word with no price word ("SGPT") is not looked up as a stock.
- LTIM has no data in market-data on NSE or BSE (renamed or delisted; not checked). "LTM" on the US market is LATAM Airlines.
- Only prices on NSE and BSE are shown with a currency sign; other exchanges show the bare number.
- A 1D comparison of stocks from different time zones mixes up the time axis.
- One stock's failed fetch hides the whole comparison chart.
- Web-only stock answers can contain made-up facts.
- `MARKET_DATA_PATH`'s default only works when this repository sits directly in the home folder.
- opencode's default model goes through Open WebUI, which is off.
