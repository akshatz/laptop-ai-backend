"""The research flow (research.py): search → read → check, with a second search when needed."""

import pytest

import research
import web_search


def page(url, content):
    return {"title": url, "url": url, "content": content, "published": None}


@pytest.fixture
def flow(monkeypatch):
    """Fake searches and model replies; returns what was searched."""
    def setup(checks, pages):
        searched, replies, found = [], list(checks), list(pages)

        async def search(question, previous=None, companies=None):
            searched.append(question)
            return found.pop(0)

        async def ask(prompt, tokens):
            return "tata trusts founding year" if "different search keywords" in prompt else replies.pop(0)

        monkeypatch.setattr(web_search, "search", search)
        monkeypatch.setattr(research, "_ask", ask)
        return searched

    return setup


async def test_one_search_when_the_sources_answer(flow):
    searched = flow(["YES"], [[page("a", "answer")]])
    assert [r["url"] for r in await research.gather("Q?")] == ["a"]
    assert searched == ["Q?"]


async def test_searches_again_once_with_new_keywords(flow):
    searched = flow(["NO", "NO"], [[page("a", "no")], [page("b", "still no"), page("a", "no")]])
    assert [r["url"] for r in await research.gather("Q?")] == ["b", "a"]
    assert searched == ["Q?", "tata trusts founding year"]


def test_passage_keeps_the_part_about_the_question():
    text = "\n".join(["Menu and links"] * 50 + ["Tata Trusts was founded in 1919."] + ["Other news"] * 50)
    cut = research.passage(text, "When was Tata Trusts founded?", size=200)
    assert "1919" in cut and len(cut) <= 220
