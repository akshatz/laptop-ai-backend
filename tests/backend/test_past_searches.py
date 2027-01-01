"""Pages read for one search are added to a later one that asks for the same words."""

PAGE = {"title": "Dal", "url": "https://example.test/dal", "content": "How to make dal: " + "boil lentils. " * 60}


async def _ask(client, question):
    chat = (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]
    return (await client.post(f"/chats/{chat}/messages", json={"content": question})).json()


async def test_saved_page_is_added_to_a_later_search(client, signed_in, vector_store, chain, web):
    web.needed, web.results = True, [PAGE]
    await _ask(client, "How do I make dal?")
    web.results = []
    answer = await _ask(client, "Make dal with lentils")
    assert [s["url"] for s in answer["web_sources"]] == [PAGE["url"]]


async def test_not_for_unrelated_or_changing_questions(client, signed_in, vector_store, chain, web):
    web.needed, web.results = True, [PAGE]
    await _ask(client, "How do I make dal?")
    web.results = []
    for question in ("How do I fix a bicycle?", "Latest way to make dal with lentils today"):
        answer = await _ask(client, question)
        assert not answer["web_sources"]
