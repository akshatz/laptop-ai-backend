import pytest

import chat_service
import web_search


@pytest.fixture(autouse=True)
def embeddings_only(monkeypatch):
    """The reranker service isn't there in tests; the cross-encoder cases set it up themselves."""
    monkeypatch.setattr(web_search, "RERANKER_URL", "")


class FakeEmbeddings:
    """Vectors by keyword: the question is about 'spirit'; a text is close to it if it says so."""

    async def aembed_query(self, text):
        return [1.0, 0.0]

    async def aembed_documents(self, texts):
        return [[1.0, 0.0] if "spirit" in t.lower() else [0.0, 1.0] for t in texts]


class BrokenEmbeddings:
    async def aembed_query(self, text):
        raise RuntimeError("ollama down")


def _results():
    return [{"title": "B-52 upgrade", "content": "over budget", "url": "a"},
            {"title": "Spirit takeover", "content": "costlier than expected", "url": "b"},
            {"title": "737 Max", "content": "grounding costs", "url": "c"}]


async def test_results_closest_to_the_question_come_first_and_ties_keep_their_order(monkeypatch):
    monkeypatch.setattr(chat_service, "_embeddings", FakeEmbeddings())

    ranked = await web_search.rerank("Spirit takeover cost?", _results())

    assert [r["url"] for r in ranked] == ["b", "a", "c"]


async def test_an_embedding_failure_keeps_the_original_order(monkeypatch):
    monkeypatch.setattr(chat_service, "_embeddings", BrokenEmbeddings())

    ranked = await web_search.rerank("Spirit takeover cost?", _results())

    assert [r["url"] for r in ranked] == ["a", "b", "c"]


async def test_rerank_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(chat_service, "_embeddings", FakeEmbeddings())
    monkeypatch.setattr(web_search, "RERANK", False)

    ranked = await web_search.rerank("Spirit takeover cost?", _results())

    assert [r["url"] for r in ranked] == ["a", "b", "c"]


async def test_the_reranker_service_decides_the_order_when_it_answers(monkeypatch):
    monkeypatch.setattr(web_search, "RERANKER_URL", "http://reranker:80")
    monkeypatch.setattr(chat_service, "_embeddings", BrokenEmbeddings())  # must not be needed
    asked = {}

    async def scores(question, texts):
        asked["question"], asked["texts"] = question, texts
        return [0.1, 0.2, 0.9]

    monkeypatch.setattr(web_search, "_cross_encoder_scores", scores)

    ranked = await web_search.rerank("Spirit takeover cost?", _results())

    assert [r["url"] for r in ranked] == ["c", "b", "a"]
    assert asked["question"] == "Spirit takeover cost?" and asked["texts"][0] == "B-52 upgrade. over budget"


async def test_embeddings_are_used_when_the_reranker_service_is_down(monkeypatch):
    monkeypatch.setattr(web_search, "RERANKER_URL", "http://reranker:80")
    monkeypatch.setattr(chat_service, "_embeddings", FakeEmbeddings())

    async def down(question, texts):
        raise ConnectionError("no route")

    monkeypatch.setattr(web_search, "_cross_encoder_scores", down)

    ranked = await web_search.rerank("Spirit takeover cost?", _results())

    assert [r["url"] for r in ranked] == ["b", "a", "c"]


def test_login_wall_sites_and_their_subdomains_are_blocked_but_lookalikes_are_not():
    assert web_search._blocked("https://www.instagram.com/p/abc/")
    assert web_search._blocked("https://mobile.twitter.com/x")
    assert not web_search._blocked("https://notinstagram.com/x")
    assert not web_search._blocked("https://satgurutravel.com/saudi-arabia-flight-cancellations/")
