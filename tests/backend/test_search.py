"""GET /search: your chats by title and message text."""


async def _chat(client, question):
    chat_id = (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]
    await client.post(f"/chats/{chat_id}/messages", json={"content": question})
    return chat_id


async def _search(client, q):
    return (await client.get("/search", params={"q": q})).json()


async def test_finds_words_in_titles_and_messages_once_per_chat(client, signed_in, chain, vector_store):
    chain.reply = "Try paneer curry."
    chat_id = await _chat(client, "Suggest dinner recipes")
    results = await _search(client, "recipe")
    assert [r["chat_id"] for r in results] == [chat_id]
    assert "ecipe" in results[0]["snippet"]
    assert [r["chat_id"] for r in await _search(client, "paneer")] == [chat_id]
    assert await _search(client, "cricket") == []
    assert await _search(client, "  ") == []
    assert await _search(client, "%") == []


async def test_not_deleted_or_other_peoples_chats(client, signed_in, chain, vector_store, sign_in, make_client):
    chat_id = await _chat(client, "Monsoon forecast")
    async with await make_client() as other:
        await sign_in(other, "other@example.com")
        assert await _search(other, "monsoon") == []
    await client.delete(f"/chats/{chat_id}")
    assert await _search(client, "monsoon") == []
