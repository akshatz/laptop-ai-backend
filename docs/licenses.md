# Licenses of what this stack uses

Read before charging money for it, or offering it to a company. **Not legal advice.** The code in this
repository is MIT (see [LICENSE](../LICENSE)), and MIT allows commercial use. That covers only this
repository's own code: everything below has its own terms.

How each entry was found (2027-01-01):
- **label**: the image's `org.opencontainers.image.licenses` label, read with `docker inspect`.
- **metadata**: the license field of the installed package (Python) or its `package.json` (npm).
- **model file**: the license text `ollama show <model> --license` prints.
- **memory**: written from what I know, not checked on this machine. Verify before relying on it.

## Needs attention before it is a product

| # | What | Why | What to do |
|---|---|---|---|
| 1 | **Price data from Yahoo Finance** (through `yfinance`) | The `yfinance` library is Apache-2.0, but the data is Yahoo's, offered for personal use (memory). Commercial use or resale is not what Yahoo's terms allow. | Use a licensed data provider. `MARKET_DATA_PROVIDER` exists for this; only `yfinance` is built so far. |
| 2 | **Open WebUI** | Its license is not a standard open-source one (label: `NOASSERTION`). Newer versions add branding conditions (memory). | It is being retired here. Don't offer it to customers without reading its license. |
| 3 | **authentik** | Open core: the main code is MIT, some enterprise features have a separate license (memory). The label only links to the LICENSE file. | Check that no enterprise-only feature is in use before selling. |
| 4 | **MinIO** (Milvus's storage) | The MinIO server is AGPL-3.0 (memory); the image label says Apache-2.0, which is probably the packager's license. The image is from `bitnamilegacy`, an archive that gets no updates. | Read MinIO's license; plan a newer, maintained image. |
| 5 | **AGPL components**: SearXNG (label), OpenObserve (memory), Grafana's LGTM stack (memory), Passbolt CE (label) | AGPL asks you to offer the source of *your changes* to anyone using the modified program over a network. Running them unmodified as separate services is generally fine; forking and changing them is where it bites. | Keep them unmodified (settings are not code changes), or take legal advice first. |
| 6 | **Language models**: Gemma and Llama | Commercial use is allowed, with conditions and a prohibited-use list (model file): see the table below. | Keep their notices, and check the use list against your product. |
| 7 | **SearXNG and fetched web pages** | Results come from other search engines and sites, each with its own terms. Their content is copyright of its owners. | Check the terms of the engines SearXNG asks, and how much of a page an answer may quote. |
| 8 | **Stock signals** | BUY / HOLD / SELL can count as investment advice or research in some countries (in India, SEBI's rules). Not a software license, so not covered here. | Take advice on this before showing signals to paying users. |

## Container images (`devops/docker-compose.yml`)

| Image | License | Source | Notes |
|---|---|---|---|
| caddy | Apache-2.0 | label | |
| postgres (16) | PostgreSQL License, permissive | memory | |
| ollama | MIT | memory | `latest` tag, unpinned by choice |
| milvus | Apache-2.0 | memory | |
| etcd | Apache-2.0 | memory | |
| minio (`bitnamilegacy`) | label Apache-2.0; server itself AGPL-3.0 | label, memory | see row 4 above |
| attu (Zilliz) | Apache-2.0 | memory | |
| openbao | MPL-2.0 | label | file-level copyleft: only changes to OpenBao's own files |
| authentik | MIT core, separate enterprise license | memory | label links to its LICENSE |
| open-webui | custom (`NOASSERTION`) | label | see row 2 |
| opentelemetry-collector-contrib | Apache-2.0 | label | |
| openobserve | AGPL-3.0 (enterprise features separate) | memory | no label |
| grafana/otel-lgtm (profile `lgtm`) | label Apache-2.0; Grafana, Loki, Tempo, Mimir are AGPL-3.0 | label, memory | the label is for the bundle's packaging |
| passbolt CE (profile) | AGPL-3.0 | label | |
| mariadb (Passbolt's database) | GPL-2.0 | label | used as a separate server |
| searxng | AGPL-3.0 | label | |
| docling-serve | MIT | label | models it downloads have their own licenses |
| opencode | MIT | memory | no label |
| python (slim) | PSF license; Debian packages inside vary | memory | |

## Language models (Ollama)

| Model | License | Source |
|---|---|---|
| gemma3:4b, gemma3:12b, codegemma:7b, embeddinggemma | Gemma Terms of Use (custom: commercial use allowed, with a prohibited-use policy; redistribution conditions) | model file |
| llama3.2 | Llama 3.2 Community License (custom: commercial use allowed below a very large user count; "Built with Llama" notice; acceptable-use policy) | model file |
| nomic-embed-text | Apache-2.0 | model file |
| `photo-ai` = gemma3:4b, `smart-ai` = gemma3:12b, `fast-ai` = llama3.2 | same as their base (same file as the base model) | checked by file hash |

## Python (laptop-backend)

All permissive, read from the installed packages: alembic, fastapi, langchain, langchain-milvus,
langchain-ollama, langchain-openai, langchain-text-splitters, langgraph, mcp, plotly, pydantic,
pydantic-settings, python-docx, sqlalchemy (MIT); asyncpg, hvac, opentelemetry-exporter-otlp-proto-http,
opentelemetry-sdk, python-multipart, pymilvus, bcrypt (Apache-2.0); httpx, uvicorn (BSD-3-Clause); numpy,
passlib, pypdf (BSD); email-validator (Unlicense, public domain). **orjson** is MPL-2.0 AND
(Apache-2.0 OR MIT): file-level copyleft, only if you change orjson itself.

## Python (market-data-mcp)

fastapi (MIT), mcp (MIT), uvicorn (BSD-3-Clause), yfinance (Apache-2.0, but see row 1 for the data),
**psycopg** (LGPL-3.0: fine as a library you don't modify; if you ship a modified psycopg, you share
that change).

## JavaScript (laptop-frontend)

react, react-dom, react-markdown, remark-breaks, remark-gfm, plotly.js-basic-dist, vite,
@vitejs/plugin-react, @types/react, @types/react-dom (MIT); typescript (Apache-2.0). Read from
each package's `package.json`; this lists only the direct dependencies, not what they pull in.

## Not covered

- Licenses of dependencies of dependencies (a full check needs a scanner, for example `pip-licenses`,
  `license-checker` or Trivy, and should run in CI before a release).
- Fonts, icons and images: none are bundled beyond emoji and system fonts, as far as I know.
- Your employer: see the notes in the README license section and your employment contract.
