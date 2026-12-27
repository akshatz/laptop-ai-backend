"""POST /chats/{id}/suggestions."""
import asyncio

import pytest

import chat_service
import routers.chats


@pytest.fixture
async def chat_id(client, signed_in):
    return (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]


@pytest.fixture
def suggester(monkeypatch):
    calls = []

    async def suggest(model, question, answer):
        calls.append((question, answer))
        return ["What next?"]

    monkeypatch.setattr(chat_service, "suggest_follow_ups", suggest)
    return calls


async def test_suggestions_for_the_latest_answer(client, chat_id, chain, vector_store, suggester):
    url = f"/chats/{chat_id}/suggestions"
    assert (await client.post(url)).json() == []
    await client.post(f"/chats/{chat_id}/messages", json={"content": "Hi"})
    assert (await client.post(url)).json() == ["What next?"]
    assert suggester == [("Hi", "Test reply")]


async def test_a_new_question_cancels_them(client, chat_id, chain, vector_store, monkeypatch):
    async def slow(*args):
        await asyncio.sleep(30)

    monkeypatch.setattr(chat_service, "suggest_follow_ups", slow)
    await client.post(f"/chats/{chat_id}/messages", json={"content": "Hi"})
    pending = asyncio.create_task(client.post(f"/chats/{chat_id}/suggestions"))
    for _ in range(200):
        if routers.chats._SUGGESTING:
            break
        await asyncio.sleep(0.01)
    await client.post(f"/chats/{chat_id}/messages", json={"content": "Again"})
    assert (await asyncio.wait_for(pending, 5)).json() == []


async def test_someone_elses_chat(client, chat_id, sign_in, make_client):
    async with await make_client() as other:
        await sign_in(other, "other@example.com")
        assert (await other.post(f"/chats/{chat_id}/suggestions")).status_code == 404


def test_reply_is_cleaned_up():
    reply = 'Here are some:\n1. "What is A?"\n- What is B?\n\nWhat is C?\nWhat is D?'
    assert chat_service.parse_follow_ups(reply) == ["What is A?", "What is B?", "What is C?"]


async def test_sources_and_suggestions_survive_a_reload(client, chat_id, chain, vector_store, suggester, web):
    web.needed = True
    web.results = [{"title": "T", "url": "https://example.test/a", "content": "c"}]
    await client.post(f"/chats/{chat_id}/messages?stream=true", json={"content": "Hi"})
    await client.post(f"/chats/{chat_id}/suggestions")
    answer = (await client.get(f"/chats/{chat_id}/messages")).json()[-1]
    assert answer["web_searched"] is True
    assert answer["web_sources"] == [{"title": "T", "url": "https://example.test/a"}]
    assert answer["follow_ups"] == ["What next?"]
    await client.post(f"/chats/{chat_id}/suggestions")
    assert len(suggester) == 1
    web.needed, web.results = False, []
    url = f"/chats/{chat_id}/messages/{answer['id']}/regenerate"
    again = (await client.post(url)).json()
    assert (again["web_sources"], again["follow_ups"]) == ([], [])
