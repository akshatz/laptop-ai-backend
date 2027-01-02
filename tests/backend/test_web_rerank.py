import chat_service
import web_search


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
