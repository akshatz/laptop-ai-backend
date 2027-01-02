"""Web search for chat answers, used only when the question needs it.

For each question a short prompt asks a model whether answering needs current information from
the web (WEB) or not (NO); only WEB searches SearXNG (same instance Open WebUI uses). The result
snippets (title, URL, text) become numbered sources in the answer's context; for the top
WEB_SEARCH_FETCH_PAGES results with a readable page, that text is used instead. Any failure (model
or SearXNG down, timeout) means answering without the web rather than failing the chat.
WEB_SEARCH=auto (default) decides per question (market and organisation questions always search,
about_market, about_organisation), `always` skips the decision, `off` disables it."""

import asyncio
import logging
import os
import re
from itertools import zip_longest
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
import tracing

import chat_service
import guardrails
from chat_service import DEFAULT_CHAT_MODEL, OLLAMA_BASE_URL

logger = logging.getLogger(__name__)

WEB_SEARCH = os.environ.get("WEB_SEARCH", "auto").lower()
SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://searxng:8080/search")
DECISION_MODEL = os.environ.get("WEB_SEARCH_DECISION_MODEL", DEFAULT_CHAT_MODEL)
MAX_RESULTS = int(os.environ.get("WEB_SEARCH_RESULTS", "5"))
# The top results' pages are downloaded and their text used instead of SearXNG's one-line
# snippets (a snippet never holds a whole recipe or table). 0 = snippets only.
FETCH_PAGES = int(os.environ.get("WEB_SEARCH_FETCH_PAGES", str(MAX_RESULTS)))
PAGE_CHARS = int(os.environ.get("WEB_SEARCH_PAGE_CHARS", "3000"))
PAGE_TIMEOUT = 8
# The candidates are ordered by how close their title and snippet are to the question (the same
# embedding model as the documents) before the top ones are read. false = SearXNG's order.
RERANK = os.environ.get("WEB_SEARCH_RERANK", "true").lower() not in ("false", "0", "off", "no")
RERANK_CHARS = 500
# Sites whose pages are a login wall for a fetcher (the text comes back empty, so an answer would cite
# a source that says nothing); a result from one of them, or a subdomain, is dropped.
BLOCKED_DOMAINS = tuple(d.strip().lower() for d in os.environ.get(
    "WEB_SEARCH_BLOCKED_DOMAINS",
    "instagram.com,facebook.com,fb.com,x.com,twitter.com,tiktok.com,linkedin.com,pinterest.com").split(",")
    if d.strip())
# A cross-encoder (bge-reranker-large, the `reranker` service) reads the question and each result
# together, which the embedding order below can't; empty = skip it.
RERANKER_URL = os.environ.get("RERANKER_URL", "http://reranker:80").rstrip("/")
RERANKER_TIMEOUT = float(os.environ.get("RERANKER_TIMEOUT", "30"))
# A page giving less text than this (video pages, ones built by JavaScript) counts as unreadable and
# the next result's page is used instead.
MIN_PAGE_CHARS = 500

DECISION_PROMPT = """Today is {today}. Decide whether answering the question below needs a web search.

Answer WEB if it asks about current or recent events, news, prices, rates, scores, weather,
schedules, releases, or facts that may have changed since your training, or about specific
people, places, products or companies you may not know well.
Answer NO for general knowledge, explanations, definitions, maths, coding, writing (letters,
poems, stories), translation, recipes and cooking, ideas and suggestions, greetings, or questions
about the user's own documents or the conversation.

{previous}Question: {question}

Answer with one word, WEB or NO:"""


def _earlier(previous: str | None) -> str:
    """The chat's previous question, so a follow-up ("is it not in defence?") can be understood."""
    if not previous:
        return ""
    return f"Earlier question in this chat (only to understand the new one): {previous[:300]}\n"


# The small decision model says NO to many company and share questions ("How do you see BEL over
# next 5 years?"), so these are searched without asking it.
_MARKET = re.compile(r"\b(share price|stock price|shares of|stocks|sensex|nifty|ipo|dividend|market cap|"
                     r"good buy|invest in)\b", re.IGNORECASE)
# Capitals that aren't a company's ticker.
_NOT_TICKERS = {"AI", "AM", "API", "CPU", "CSS", "CV", "DIY", "EMI", "FAQ", "GPU", "GST", "HTML", "ID",
                "LLM", "OK", "BUY", "HOLD", "SELL", "PC", "PDF", "PM", "RAM", "SQL", "TV", "USB"}
_FOLLOW_UP = re.compile(r"^(is|are|was|does|do|did|will|would|should|can|has|have|what|how|why|when|who)\b"
                        r".*\b(it|its|they|their|them|that company)\b|^why (buy|hold|sell)\b", re.IGNORECASE)


def _about_market(text: str) -> bool:
    if _MARKET.search(text):
        return True
    # Text typed all in capitals says nothing about tickers.
    return text != text.upper() and any(w not in _NOT_TICKERS for w in re.findall(r"\b[A-Z]{2,10}\b", text))


def about_market(question: str, previous: str | None = None) -> bool:
    """A question about a company or the market, or a follow-up to one."""
    if _about_market(question):
        return True
    return bool(previous and _FOLLOW_UP.search(question.strip()) and _about_market(previous))


# A named organisation ("State Bank of India", "Tata Sons"): the small decision model answers NO to
# these, and the chat model then says it doesn't know. The kind of body must be capitalised with a
# name beside it, so "how does a bank work?" is still left to the model.
_KIND = (r"(?:Bank|Trusts?|Sons|Group|Ltd|Limited|Corporation|Company|Industries|Institute|Foundation|"
         r"Authority|Commission|Board|Ministry|Organi[sz]ation|University|Motors)")
_ORGANISATION = re.compile(rf"\b[A-Z][\w&'-]*(?<!Dear) {_KIND}\b|\b{_KIND} of (?:the )?[A-Z]")
# Writing that only mentions one needs no search.
_WRITING = re.compile(r"\b(write|draft|compose|translate|rephrase|rewrite|poem|story|letter|email)\b", re.IGNORECASE)


def _about_organisation(text: str) -> bool:
    # A capitalised first word ("Which Bank…", "A Company…") is not a name.
    text = re.sub(r"^\s*(?:Which|What|Who|Where|When|Why|How|The|A|An|Is|Are|Does|Do|Can|My|Our) ", "", text)
    return bool(_ORGANISATION.search(text)) and not _WRITING.search(text)


def about_organisation(question: str, previous: str | None = None) -> bool:
    """A question about a named organisation, or a follow-up to one."""
    if _about_organisation(question):
        return True
    return bool(previous and _FOLLOW_UP.search(question.strip()) and _about_organisation(previous))


@tracing.traced("web_decision")
async def needs_web_search(question: str, previous: str | None = None) -> bool:
    if WEB_SEARCH == "off":
        return False
    if WEB_SEARCH == "always" or about_market(question, previous) or about_organisation(question, previous):
        return True
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=30) as client:
            response = await client.post("/api/generate", json={
                "model": DECISION_MODEL,
                "prompt": DECISION_PROMPT.format(today=date.today().isoformat(), question=question,
                                                 previous=_earlier(previous)),
                "stream": False,
                "options": {"temperature": 0, "num_predict": 3},
            })
            response.raise_for_status()
    except httpx.HTTPError:
        return False
    return response.json().get("response", "").strip().upper().startswith("WEB")


QUERY_PROMPT = """Today is {today}. Turn the question below into search engine keywords (3-8 words).
Do not answer it or judge whether it can be answered: only name what to look up, including
questions about the future. Fix spelling mistakes, keep names and places. If the question refers to
the earlier one ("it", "they", "that company"), use the name from the earlier question. Reply with
the keywords only, no quotes. Use only what the question names: add no other topics, events or
years.

{previous}Question: {question}

Query:"""


# A model sometimes replies with a refusal or a sentence instead of keywords, and searching for that
# returns pages about refusals. Whatever the model, such a reply isn't used.
_NOT_A_QUERY = re.compile(r"^(i\b|i'm\b|sorry\b|as an\b|unfortunately\b|here\b|sure\b)|"
                          r"\b(i can|i cannot|i am|cannot (fulfil|provide|answer)|can't)", re.IGNORECASE)
_FILLER = {"a", "about", "an", "and", "are", "at", "be", "can", "could", "do", "does", "for", "from", "give",
           "graph", "chart", "how", "i", "in", "is", "it", "its", "me", "my", "not", "of", "on", "or", "over",
           "please", "see", "show", "tell", "that", "the", "their", "them", "they", "think", "this", "to",
           "view", "was", "what", "when", "where", "which", "who", "why", "will", "with", "would", "you",
           "your"}


def _usable(query: str) -> bool:
    return bool(query) and len(query.split()) <= 12 and not _NOT_A_QUERY.search(query)


def _for_search(query: str, question: str, previous: str | None) -> str:
    """Drops "graph"/"chart" (we can't draw one, and they pull in unrelated pages) and adds "share"
    to a company question, so a ticker like BEL finds the company."""
    words = [w for w in query.split() if w.lower() not in ("graph", "chart")]
    if about_market(question, previous) and not any(w.lower() in ("share", "shares", "stock", "stocks",
                                                                   "sensex", "nifty", "ipo") for w in words):
        words.append("share")
    return " ".join(words) or question


def keywords(question: str, previous: str | None = None) -> str:
    """The query without a model: the question's words minus filler, after the previous question's
    for a follow-up; "share" is added to company questions."""
    text = question
    if previous and re.search(r"\b(it|its|they|their|them|that company)\b", question, re.IGNORECASE):
        text = f"{previous} {question}"
    words = [w for w in re.findall(r"[\w&.-]*\w", text) if w.lower() not in _FILLER]
    return _for_search(" ".join(dict.fromkeys(words)), question, previous)


@tracing.traced("search_query")
async def search_query(question: str, previous: str | None = None) -> str:
    """Keyword query for the question (the raw sentence matched words like "your", 2026-10-20);
    keywords() when it fails or isn't a query."""
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=30) as client:
            response = await client.post("/api/generate", json={
                "model": DECISION_MODEL,
                "prompt": QUERY_PROMPT.format(today=date.today().isoformat(), question=question,
                                              previous=_earlier(previous)),
                "stream": False,
                "options": {"temperature": 0, "num_predict": 24},
            })
            response.raise_for_status()
    except httpx.HTTPError:
        return keywords(question, previous)
    lines = response.json().get("response", "").strip().splitlines()
    query = lines[0].strip().strip('"\'') if lines else ""
    return _for_search(query, question, previous) if _usable(query) else keywords(question, previous)


@tracing.traced("search_engine")
async def _searxng(params: dict) -> list[dict]:
    tracing.add_text("search_query", str(params.get("q", "")))
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(SEARXNG_URL, params={**params, "format": "json"})
            response.raise_for_status()
    except httpx.HTTPError:
        return []
    return response.json().get("results", [])


# Questions about the years ahead: today's news says little, forecast and analysis pages do.
_OUTLOOK = re.compile(r"\b(next (few |\d+ )?years?|long[- ]term|outlook|forecast|future|target price|price target|"
                      r"by 20\d\d|in 20[3-9]\d)\b", re.IGNORECASE)


# Added to an outlook question: without it the sources-only prompt made small models reply that
# nothing was found, although the sources held forecasts.
OUTLOOK_HINT = ("\n\n(Nobody knows the future, so don't refuse for that reason. List the price targets "
                "and forecasts the sources give, each with its year and source number like [1], and say "
                "they are other people's estimates. No graph is needed.)")


# "Will BEL keep rising?", "is the Sensex going to fall?": asks where a price is headed.
_DIRECTION = re.compile(r"\b(?:will|going to|expected to)\b[^?!]{0,80}?\b(?:rise|rising|fall|falling|"
                        r"go(?:ing)? (?:up|down|higher|lower)|increase|decrease|drop|crash|rally|recover)\b",
                        re.IGNORECASE)


# For those: an analysis of the evidence, not a yes or no and not just a list of targets.
DIRECTION_HINT = ("\n\n(Don't answer yes or no and don't refuse: nobody knows the future. Analyse what the "
                  "sources show, under these headings: What could push it up, What could pull it down, Analyst views (each target with its year). End with a short "
                  "summary of which way the evidence leans and how unsure that is. Cite source numbers "
                  "like [1]. Use only the sources. The trend and the current price are added for you: don't "
                  "write them. No buy or sell advice. No graph.)")


def asks_direction(question: str) -> bool:
    return bool(_DIRECTION.search(question))


def is_outlook(question: str) -> bool:
    return bool(_OUTLOOK.search(question)) or asks_direction(question)


# Words that say what kind of answer is wanted, not what it is about: a result needn't contain them.
_GENERIC = _FILLER | {"analysis", "close", "current", "details", "forecast", "future", "headlines", "latest",
                      "live", "news", "next", "outlook", "price", "prices", "recent", "share", "shares", "stock",
                      "stocks", "today", "today's", "todays", "tomorrow", "top", "update", "updates", "week",
                      "month", "year", "years", "yesterday"}
# A search stops widening once it has this many results about the subject.
ENOUGH_RESULTS = 3


def _mentions(result: dict, query: str) -> tuple[int, int]:
    """(how many distinctive words of the query a result mentions, how many there are), a word
    counting by its first 5 letters, so "Corp" finds "Corporation"."""
    words = [w for w in re.findall(r"[^\W\d_][\w'&-]+", query.lower()) if w not in _GENERIC]
    text = " ".join(str(result.get(k) or "") for k in ("title", "content", "url")).lower()
    return sum(w[:5] in text for w in words), len(words)


def _about(result: dict, query: str) -> bool:
    """Whether a result mentions every distinctive word. Without this, fresh news on other cities'
    bonds hid older pages on Vadodara's."""
    found, wanted = _mentions(result, query)
    return found == wanted


# "A vs B vs C …": each item is searched on its own, or the best known one takes every result.
_VERSUS = re.compile(r"\s+(?:vs\.?|versus)\s+", re.IGNORECASE)
_ASKING = re.compile(r"^\s*(compare|which is (a )?better|what is (a )?better|should i (buy|invest in))\s*:?\s+",
                     re.IGNORECASE)
# Where the last item ends and what is asked about all of them begins.
_ABOUT_ALL = re.compile(r"\s*(?::|,)\s+|\s+(?=(?:as|for|in|on|regarding|based on|with respect to|tax\w*|returns?)\b)",
                        re.IGNORECASE)
MAX_COMPARED = 4


def compared_queries(question: str) -> list[str]:
    """One keyword query per compared item of an "A vs B" question, each with the words asked about
    all of them; [] for any other question. A ticker such as BEL gets "share" (keywords)."""
    parts = _VERSUS.split(question.strip().rstrip("?.! "))
    if len(parts) < 2:
        return []
    parts[0] = _ASKING.sub("", parts[0])
    last = _ABOUT_ALL.split(parts[-1], maxsplit=1)
    parts[-1], about = last[0], last[1] if len(last) > 1 else ""
    return [keywords(f"{item} {about}".strip()) for item in parts[:MAX_COMPARED] if item.strip()]


async def _find(query: str, outlook: bool) -> list[dict]:
    """SearXNG's results for one query, not yet trimmed: see search."""
    raw, every = {}, {}
    searches = [{"categories": "news", "time_range": "day"}, {"categories": "news", "time_range": "month"}, {}]
    if outlook:
        searches.insert(0, searches.pop())
    for params in searches:
        found = await _searxng({"q": query, **params})
        for r in found:
            every.setdefault(r.get("url"), r)
            if _about(r, query):
                raw.setdefault(r.get("url"), r)
        if len(raw) >= ENOUGH_RESULTS:
            break
    # sorted() keeps the search order (freshest first) between equally good ones.
    return list(raw.values()) or sorted(every.values(), key=lambda r: -_mentions(r, query)[0])


_LEGAL_SUFFIX = re.compile(r"[\s,]+(limited|ltd|inc|incorporated|corporation|corp|company|plc)\.?$", re.IGNORECASE)


def _is_company(result: dict, name: str, ticker: str) -> bool:
    """Whether a page is about this listed company: it names it, or quotes its exchange ticker.
    The bare ticker isn't enough ("BEL" also finds Bel Fuse and the Beldex coin)."""
    text = " ".join(str(result.get(k) or "") for k in ("title", "content"))
    short = _LEGAL_SUFFIX.sub("", name)
    return bool(re.search(rf"\b{re.escape(short)}(?!\w)", text, re.IGNORECASE)
                or re.search(rf"\b(NSE|BSE|NYSE|NASDAQ)\s*:\s*{re.escape(ticker)}\b|\b{re.escape(ticker)}\.(NS|BO)\b",
                             text, re.IGNORECASE))


async def _find_companies(companies: list[tuple[str, str]], outlook: bool) -> list[dict]:
    """Each company searched by its name, keeping only pages about it."""
    found = []
    for name, ticker in companies[:MAX_COMPARED]:
        what = "share price target forecast" if outlook else "share news"
        raw = await _find(f"{_LEGAL_SUFFIX.sub('', name)} {what}", outlook)
        found.append([r for r in raw if _is_company(r, name, ticker)])
    turns = [r for group in zip_longest(*found) for r in group if r]
    return list({r.get("url"): r for r in turns}.values())


def _blocked(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in BLOCKED_DOMAINS)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0


async def _cross_encoder_scores(question: str, texts: list[str]) -> list[float]:
    """The reranker service's score for each text (same order as `texts`). TEI's /rerank returns
    [{"index": i, "score": s}, ...] best first."""
    async with httpx.AsyncClient(timeout=RERANKER_TIMEOUT) as client:
        response = await client.post(f"{RERANKER_URL}/rerank",
                                     json={"query": question, "texts": texts, "truncate": True})
        response.raise_for_status()
    scores = [0.0] * len(texts)
    for item in response.json():
        scores[item["index"]] = float(item["score"])
    return scores


async def rerank(question: str, results: list[dict]) -> list[dict]:
    """`results` best first: by the reranker service when it answers (the question and each result's
    title and snippet read together), else by how close their embeddings are; equal scores keep their
    order (freshest first). Any failure keeps the order it came in, so a search never fails because
    of this."""
    if not RERANK or len(results) < 2:
        return results
    texts = [f"{r['title']}. {r['content'][:RERANK_CHARS]}" for r in results]
    scores = None
    if RERANKER_URL:
        try:
            scores = await _cross_encoder_scores(question, texts)
        except Exception as exc:
            logger.warning("reranker service skipped, using embeddings: %s", type(exc).__name__)
    if scores is not None:
        order = sorted(range(len(results)), key=lambda i: -scores[i])
        return [results[i] for i in order]
    try:
        # Read here, not at import, so chat_service's embeddings can be swapped in tests.
        embeddings = chat_service._embeddings
        query = await embeddings.aembed_query(question)
        scores = [_cosine(query, v) for v in await embeddings.aembed_documents(texts)]
    except Exception as exc:
        logger.warning("web search rerank skipped: %s", type(exc).__name__)
        return results
    order = sorted(range(len(results)), key=lambda i: -scores[i])
    return [results[i] for i in order]


async def search(question: str, previous: str | None = None,
                 companies: list[tuple[str, str]] | None = None) -> list[dict]:
    """Top results as {title, url, content, published}; empty on any error. The freshest news
    first (last day, then last month), then general web results, going on until enough results are
    about the subject (_about); if none are (a comparison of several things, a typo), the results
    of all of them that mention the most of its words. `published` is the
    day a source came out (YYYY-MM-DD) or None. With `companies` ((name, ticker) pairs known from
    market data), they are searched by name and pages about anything else are dropped."""
    outlook = is_outlook(question)
    queries = [] if companies else compared_queries(question)
    single = False  # a comparison is interleaved on purpose, so each item keeps its share
    if companies:
        raw = await _find_companies(companies, outlook)
    elif queries:
        # One after another: the engines refuse bursts.
        found = [await _find(query, outlook) for query in queries]
        turns = [r for group in zip_longest(*found) for r in group if r]
        raw = list({r.get("url"): r for r in turns}.values())
    else:
        raw = await _find(await search_query(question, previous), outlook)
        single = True
    results = []
    for r in raw:
        if r.get("url") and not _blocked(r["url"]) and (r.get("content") or r.get("title")):
            results.append({"title": r.get("title", ""), "url": r["url"], "content": r.get("content", ""),
                            "published": _day(r.get("publishedDate"))})
        # Spares, for the ones whose page turns out unreadable (with_pages).
        if len(results) >= (MAX_RESULTS * 2 if FETCH_PAGES else MAX_RESULTS):
            break
    if single:
        results = await rerank(question, results)
    return await with_pages(results)


class _TextExtractor(HTMLParser):
    """Visible text of a page: skips scripts, styles, navigation, headers, footers and forms."""
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "form", "svg", "aside", "template"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "table"}

    # Where pages put their publish date (Open Graph, schema.org, common meta names).
    DATE_META = {"article:published_time", "og:published_time", "datepublished", "date", "pubdate",
                 "publish-date", "dc.date", "dc.date.issued"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0
        self.published: str | None = None

    def handle_starttag(self, tag, attrs):
        if self.published is None and tag in ("meta", "time"):
            a = dict(attrs)
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            value = a.get("content") if tag == "meta" else a.get("datetime")
            if value and (tag == "time" and a.get("itemprop", "").lower() == "datepublished" or key in self.DATE_META):
                self.published = value
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def parse_page(html: str) -> tuple[str, str | None]:
    """(visible text, publish date YYYY-MM-DD or None) of a page."""
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        return "", None
    # JSON-LD ("datePublished": "...") sits in a <script>, which the text skips.
    published = parser.published
    if not published:
        found = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
        published = found.group(1) if found else None
    return _page_text_from(parser), _day(published)


def _day(value: str | None) -> str | None:
    """YYYY-MM-DD from an ISO-ish date (SearXNG's publishedDate, meta tags), else None."""
    found = re.match(r"\s*(\d{4}-\d{2}-\d{2})", value or "")
    return found.group(1) if found else None


def page_text(html: str) -> str:
    return parse_page(html)[0]


def _page_text_from(parser: "_TextExtractor") -> str:
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    # Very short lines are mostly menus and buttons.
    return "\n".join(line for line in lines if len(line) > 25)


async def _fetch_page(client: httpx.AsyncClient, url: str) -> tuple[str, str | None]:
    """(page text, publish date) or ("", None)."""
    try:
        response = await client.get(url)
        if response.status_code != 200 or "html" not in response.headers.get("content-type", ""):
            return "", None
        text, published = parse_page(response.text)
        return text[:PAGE_CHARS], published
    except (httpx.HTTPError, UnicodeDecodeError):
        return "", None


@tracing.traced("read_pages")
async def with_pages(results: list[dict]) -> list[dict]:
    """At most MAX_RESULTS of `results`, in order. Up to FETCH_PAGES of them have `content` replaced
    by their page text (and `published` filled from the page when SearXNG had no date); when a page
    can't be read, the next result's is tried, and results with text are kept ahead of the rest,
    which keep their snippets."""
    if not FETCH_PAGES or not results:
        return results[:MAX_RESULTS]
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) laptop-backend/1.0", "Accept-Language": "en-IN,en;q=0.9"}
    results = list(results)
    read: dict[int, dict] = {}
    start = 0
    async with httpx.AsyncClient(timeout=PAGE_TIMEOUT, follow_redirects=True, headers=headers) as client:
        while len(read) < FETCH_PAGES and start < len(results):
            batch = results[start:start + FETCH_PAGES - len(read)]
            pages = await asyncio.gather(*(_fetch_page(client, r["url"]) for r in batch))
            for i, (r, (text, published)) in enumerate(zip(batch, pages), start=start):
                results[i] = r = {**r, "published": r.get("published") or published}
                if len(text) >= MIN_PAGE_CHARS and len(text) > len(r["content"]):
                    read[i] = {**r, "content": text}
            start += len(batch)
    others = [i for i in range(len(results)) if i not in read][:max(MAX_RESULTS - len(read), 0)]
    return [read.get(i, results[i]) for i in sorted([*read, *others])]


def as_context(results: list[dict]) -> str:
    """Numbered sources, each with its publish date so the model can tell old figures from today's."""
    return "\n\n".join(
        f"[{i}] {guardrails.screen(r['title'])} ({r['url']}) — "
        + (f"published {r['published']}" if r.get("published") else "publish date unknown")
        + f"\n{guardrails.screen(r['content'])}"
        for i, r in enumerate(results, start=1)
    )
