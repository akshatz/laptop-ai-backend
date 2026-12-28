"""web_search.about_market: company and market questions searched without asking the model."""
import web_search
import pytest

BEL = "How do you see BEL over next 5 years in a graph?"


@pytest.mark.parametrize("question, previous, expected", [
    (BEL, None, True),
    ("Is it not in defence?", BEL, True),
    ("What is the share price of Infosys", None, True),
    ("Is it a good buy?", None, True),
    ("Make it shorter", BEL, False),
    ("Thank you!", BEL, False),
    ("Is it healthy?", "Give me a recipe for poha", False),
    ("Explain HTML to me", None, False),
    ("GIVE ME A RECIPE", None, False),
    ("Write a poem about rain", None, False),
])
def test_about_market(client, question, previous, expected):
    import web_search
    assert web_search.about_market(question, previous) is expected


@pytest.mark.parametrize("reply", [
    "I can't provide a search query for a company's future performance.",
    "I cannot fulfill this request.",
    "Sorry, that is not possible",
    "",
])
async def test_a_refusal_is_never_searched(client, monkeypatch, web, reply):
    import httpx
    import web_search

    real = httpx.AsyncClient
    handler = httpx.MockTransport(lambda request: httpx.Response(200, json={"response": reply}))
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **kwargs: real(transport=handler, **kwargs))
    assert await web_search.search_query(BEL) == "BEL next 5 years share"
    assert await web_search.search_query("Is it not in defence?", BEL) == "BEL next 5 years defence share"


async def test_graph_is_dropped_and_share_added(client, monkeypatch, web):
    import httpx
    import web_search

    real = httpx.AsyncClient
    handler = httpx.MockTransport(lambda request: httpx.Response(200, json={"response": "BEL graph future"}))
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **kwargs: real(transport=handler, **kwargs))
    assert await web_search.search_query(BEL) == "BEL future share"


@pytest.mark.parametrize("question, first", [(BEL, {}), ("What is the Sensex today?", {"categories": "news", "time_range": "day"})])
async def test_outlook_questions_search_general_pages_first(client, monkeypatch, web, question, first):
    import web_search

    asked = []

    async def searxng(params):
        asked.append({k: v for k, v in params.items() if k != "q"})
        # Three results about the subject: enough to stop at the first search.
        return [{"url": f"https://x/{i}", "title": params["q"], "content": "c"} for i in range(3)]

    async def query(question, previous=None):
        return question

    async def no_pages(results):
        return results

    monkeypatch.setattr(web_search, "_searxng", searxng)
    monkeypatch.setattr(web_search, "search_query", query)
    monkeypatch.setattr(web_search, "with_pages", no_pages)
    await web.real_search(question)
    assert asked == [first]


async def test_news_about_another_subject_does_not_end_the_search(client, monkeypatch, web):
    async def query(question, previous=None):
        return "Vadodara Municipal Corp Bond"

    async def searxng(params):
        if params.get("categories") == "news":
            return [{"url": "https://example.test/b", "title": "Bengaluru municipal corporation bond"}]
        return [{"url": "https://example.test/v", "title": "Vadodara Municipal Corporation bonds"}]

    monkeypatch.setattr(web_search, "search_query", query)
    monkeypatch.setattr(web_search, "_searxng", searxng)
    monkeypatch.setattr(web_search, "FETCH_PAGES", 0)
    assert [r["url"] for r in await web.real_search("x")] == ["https://example.test/v"]


async def test_with_no_full_match_the_best_results_of_every_search_are_used(client, monkeypatch, web):
    async def query(question, previous=None):
        return "BEL gold bond taxability"

    async def searxng(params):
        if params.get("time_range") == "day":
            return [{"url": "https://example.test/etf", "title": "Gold ETFs"}]
        return [] if params.get("categories") else [{"url": "https://example.test/tax", "title": "Gold bond taxability"}]

    monkeypatch.setattr(web_search, "search_query", query)
    monkeypatch.setattr(web_search, "_searxng", searxng)
    monkeypatch.setattr(web_search, "FETCH_PAGES", 0)
    assert [r["url"] for r in await web.real_search("x")] == ["https://example.test/tax", "https://example.test/etf"]


@pytest.mark.parametrize("question, items", [
    ("BEL vs gold vs Bond as investment options and their taxability in India", ["BEL", "gold", "Bond"]),
    ("Compare iPhone versus Pixel for photography", ["iPhone", "Pixel"]),
    ("What is the gold price today?", []),
])
def test_compared_items_get_their_own_query(client, question, items):
    queries = web_search.compared_queries(question)
    assert [q.split()[0] for q in queries] == items
    if "India" in question:
        assert all("India" in q for q in queries) and "share" in queries[0].split()


async def test_comparison_results_are_taken_in_turn(client, monkeypatch, web):
    async def searxng(params):
        item = params["q"].split()[0]
        return [{"url": f"https://example.test/{item}/{i}", "title": params["q"]} for i in range(3)]

    monkeypatch.setattr(web_search, "_searxng", searxng)
    monkeypatch.setattr(web_search, "FETCH_PAGES", 0)
    results = await web.real_search("Rice vs wheat")
    assert [r["url"].split("/")[3] for r in results[:4]] == ["Rice", "wheat", "Rice", "wheat"]


@pytest.mark.parametrize("question, previous, expected", [
    ("When was the State Bank of India formed?", None, True),
    ("What role do the philanthropic trusts play in Tata Sons?", None, True),
    ("When were the Sir Ratan Tata Trust and the Sir Dorabji Tata Trust established?", None, True),
    ("Who heads it?", "Tell me about the Reserve Bank of India", True),
    ("How does a bank work?", None, False),
    ("Which Company law applies to a partnership?", None, False),
    ("Write a letter to State Bank of India about my card", None, False),
    ("Dear Company, is this greeting fine?", None, False),
])
def test_about_organisation(client, question, previous, expected):
    assert web_search.about_organisation(question, previous) is expected
