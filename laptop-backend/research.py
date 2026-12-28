"""Multi-step web research (ROADMAP step 7), in place of one search when RESEARCH_AGENT is on:

    search → read → check ─ enough ──→ (chats.py writes the answer)
       ↑                    │
       └──── not enough ────┘   once more, with different keywords

read keeps the part of each page that is about the question, so a small model isn't handed pages of
menus and unrelated news; check asks DECISION_MODEL whether those parts answer it. The answer is
written by the same sources-only code as without this, so evals compare only the gathering.
"""

import os
import re
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

import tracing
import web_search

ENABLED = os.environ.get("RESEARCH_AGENT", "false").lower() in ("true", "1", "yes")
MAX_ROUNDS = 2
PASSAGE_CHARS = 1500

CHECK_PROMPT = """Sources:
{sources}

Question: {question}

Do the sources above contain the answer to the question? Answer with one word, YES or NO:"""

RETRY_PROMPT = """A web search for "{query}" did not answer this question: {question}

Write different search keywords (3-8 words) for it. Reply with the keywords only, no quotes.

Query:"""


class State(TypedDict, total=False):
    question: str
    previous: str | None
    companies: list
    rounds: int
    query: str
    found: list[dict]
    results: list[dict]
    enough: bool


async def _ask(prompt: str, tokens: int) -> str:
    """One short reply from the decision model; "" when it can't be reached."""
    try:
        async with httpx.AsyncClient(base_url=web_search.OLLAMA_BASE_URL, timeout=90) as client:
            response = await client.post("/api/generate", json={
                "model": web_search.DECISION_MODEL, "prompt": prompt, "stream": False,
                "options": {"temperature": 0, "num_predict": tokens, "num_ctx": 8192},
            })
            response.raise_for_status()
    except httpx.HTTPError:
        return ""
    return response.json().get("response", "").strip()


def passage(text: str, question: str, size: int = PASSAGE_CHARS) -> str:
    """The `size` characters of `text` (whole lines) that mention the most of the question's words."""
    if len(text) <= size:
        return text
    words = {w for w in web_search.keywords(question).lower().split() if len(w) > 2}
    lines = [line[:size] for line in text.split("\n") if line.strip()]
    best, best_score = "", -1
    for start in range(len(lines)):
        chunk = []
        for line in lines[start:]:
            if chunk and sum(map(len, chunk)) + len(line) > size:
                break
            chunk.append(line)
        joined = "\n".join(chunk)
        lower = joined.lower()
        score = sum(w in lower for w in words) + bool(re.search(r"\d", joined)) * 0.5
        if score > best_score:
            best, best_score = joined, score
    return best


async def search(state: State) -> State:
    rounds = state.get("rounds", 0) + 1
    if rounds == 1:
        companies = {"companies": state["companies"]} if state.get("companies") else {}
        found = await web_search.search(state["question"], state.get("previous"), **companies)
        return {"rounds": rounds, "found": found, "query": state["question"]}
    lines = (await _ask(RETRY_PROMPT.format(query=state["query"], question=state["question"]), 24)).splitlines()
    query = lines[0].strip().strip('"\'') if lines else ""
    if not web_search._usable(query):
        query = web_search.keywords(state["question"], state.get("previous"))
    return {"rounds": rounds, "found": await web_search.search(query), "query": query}


async def read(state: State) -> State:
    new = [{**r, "content": passage(r["content"], state["question"])} for r in state["found"]]
    # The newer search first: the earlier one didn't answer.
    merged = {r["url"]: r for r in [*new, *state.get("results", [])]}
    return {"results": list(merged.values())[:web_search.MAX_RESULTS]}


async def check(state: State) -> State:
    if not state["results"]:
        return {"enough": False}
    with tracing.span("research_check") as step:
        reply = await _ask(CHECK_PROMPT.format(sources=web_search.as_context(state["results"]),
                                               question=state["question"]), 3)
        # Unreachable or unclear: don't spend another search on it.
        enough = not reply.upper().startswith("NO")
        step.set_attribute("enough", enough)
    return {"enough": enough}


def _next(state: State) -> str:
    return END if state["enough"] or state["rounds"] >= MAX_ROUNDS else "search"


def _build():
    graph = StateGraph(State)
    for node in (search, read, check):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "search")
    graph.add_edge("search", "read")
    graph.add_edge("read", "check")
    graph.add_conditional_edges("check", _next, ["search", END])
    return graph.compile()


_GRAPH = _build()


@tracing.traced("research")
async def gather(question: str, previous: str | None = None,
                 companies: list[tuple[str, str]] | None = None) -> list[dict]:
    """Sources for `question`, as web_search.search returns them."""
    state = await _GRAPH.ainvoke({"question": question, "previous": previous, "companies": companies or []})
    return state["results"]
