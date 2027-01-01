"""The same first question again gets the stored answer without asking the model."""


async def _ask(client, question, model="llama3.2"):
    chat = (await client.post("/chats", json={"title": "New Chat", "model_id": model})).json()["id"]
    return chat, (await client.post(f"/chats/{chat}/messages", json={"content": question})).json()


async def test_same_question_is_reused(client, signed_in, vector_store, chain):
    await _ask(client, "How do I make dal?")
    _, second = await _ask(client, "how do I  make dal")
    assert len(chain.calls) == 1
    assert second["content"].startswith("Test reply") and "Reused" in second["content"]


async def test_not_reused_when_it_may_have_changed(client, signed_in, vector_store, chain):
    for question in ("What is the weather today?", "What is the Infosys share price?"):
        await _ask(client, question)
        await _ask(client, question)
    assert len(chain.calls) == 4


async def test_not_reused_across_people_models_or_after_dislike(client, signed_in, sign_in, make_client,
                                                               vector_store, chain):
    chat, answer = await _ask(client, "How do I make dal?")
    await _ask(client, "How do I make dal?", model="fast-ai")
    async with await make_client() as other:
        await sign_in(other, "meera@example.com")
        await _ask(other, "How do I make dal?")
    assert len(chain.calls) == 3
    await _ask(client, "What is a roux?")
    chat, answer = await _ask(client, "What is tempering?")
    await client.put(f"/chats/{chat}/messages/{answer['id']}/feedback", json={"rating": -1})
    await _ask(client, "What is tempering?")
    assert len(chain.calls) == 6


async def test_regenerated_answer_is_the_one_reused(client, signed_in, vector_store, chain):
    chat, answer = await _ask(client, "How do I make dal?")
    chain.reply = "Better reply"
    await client.post(f"/chats/{chat}/messages/{answer['id']}/regenerate")
    _, again = await _ask(client, "How do I make dal?")
    assert again["content"].startswith("Better reply") and len(chain.calls) == 2


async def test_deleted_chat_is_not_reused(client, signed_in, vector_store, chain):
    chat, _ = await _ask(client, "How do I make dal?")
    await client.delete(f"/chats/{chat}")
    await _ask(client, "How do I make dal?")
    assert len(chain.calls) == 2
