"""`?stream=true` on send and regenerate, and POST /chats/{id}/stop."""
import asyncio
import json
import uuid

import pytest

import routers.chats


@pytest.fixture
async def chat_id(client, signed_in):
    return (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]


def _events(response):
    return [json.loads(line) for line in response.text.splitlines()]


async def _messages(client, chat_id):
    return (await client.get(f"/chats/{chat_id}/messages")).json()


async def _ask(client, chat_id):
    return await client.post(f"/chats/{chat_id}/messages?stream=true", json={"content": "Hi"})


async def _stop_while_answering(client, chat_id, request):
    """Runs the streaming `request` (its chain held after the first word) and stops it."""
    pending = asyncio.create_task(request)
    for _ in range(200):
        if uuid.UUID(chat_id) in routers.chats._RUNNING:
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)
    assert (await client.post(f"/chats/{chat_id}/stop")).status_code == 204
    return _events(await asyncio.wait_for(pending, 5))


async def test_answer_arrives_in_pieces_and_is_stored(client, chat_id, chain, vector_store):
    events = _events(await _ask(client, chat_id))
    assert [e["type"] for e in events] == ["status", "status", "token", "token", "done"]
    assert [e["text"] for e in events if e["type"] == "token"] == ["Test ", "reply"]
    assert events[-1]["type"] == "done"
    assert events[-1]["message"]["content"] == "Test reply"
    assert [m["content"] for m in await _messages(client, chat_id)] == ["Hi", "Test reply"]


async def test_model_failure_is_an_error_event_and_the_question_is_kept(client, chat_id, chain, vector_store):
    chain.error = RuntimeError("down")
    events = _events(await _ask(client, chat_id))
    assert events[-1]["type"] == "error" and "llama3.2" in events[-1]["detail"]
    assert [m["content"] for m in await _messages(client, chat_id)] == ["Hi"]


async def test_stop_keeps_the_text_so_far(client, chat_id, chain, vector_store):
    chain.hold = True
    events = await _stop_while_answering(client, chat_id, _ask(client, chat_id))
    assert events[-1]["message"]["content"] == "Test "
    assert [m["content"] for m in await _messages(client, chat_id)] == ["Hi", "Test "]
    assert not routers.chats._RUNNING


async def test_second_question_while_answering_is_refused(client, chat_id, chain, vector_store):
    chain.hold = True
    async def second():
        response = await client.post(f"/chats/{chat_id}/messages", json={"content": "Again"})
        assert response.status_code == 409
    first = asyncio.create_task(_ask(client, chat_id))
    await asyncio.sleep(0.3)
    await second()
    await client.post(f"/chats/{chat_id}/stop")
    await asyncio.wait_for(first, 5)


async def test_streamed_regenerate_replaces_the_answer(client, chat_id, chain, vector_store):
    answer = _events(await _ask(client, chat_id))[-1]["message"]
    chain.reply = "Better reply"
    url = f"/chats/{chat_id}/messages/{answer['id']}/regenerate?stream=true"
    message = _events(await client.post(url))[-1]["message"]
    assert (message["content"], message["regenerations"]) == ("Better reply", 1)
    assert message["earlier_versions"][0]["content"] == "Test reply"


async def test_stop_with_nothing_running(client, chat_id):
    assert (await client.post(f"/chats/{chat_id}/stop")).status_code == 204


async def test_cannot_stop_someone_elses_chat(client, chat_id, sign_in, make_client):
    async with await make_client() as other:
        await sign_in(other, "other@example.com")
        assert (await other.post(f"/chats/{chat_id}/stop")).status_code == 404


async def test_web_decision_gets_the_previous_question(client, chat_id, chain, vector_store, web):
    for question in ("Tell me about BEL", "Is it not in defence?"):
        await client.post(f"/chats/{chat_id}/messages", json={"content": question})
    assert web.previous == [None, "Tell me about BEL"]


async def test_web_answers_report_their_steps(client, chat_id, chain, vector_store, web):
    web.needed, web.results = True, [{"title": "T", "url": "https://x", "content": "c", "published": None}]
    events = _events(await _ask(client, chat_id))
    assert [e["text"] for e in events if e["type"] == "status"] == [
        "Checking your documents…", "Searching the web and reading pages…",
        "Reading 1 web sources and writing the answer…"]


async def test_the_chat_list_says_which_chats_are_being_answered(client, chat_id, chain, vector_store):
    chain.hold = True
    first = asyncio.create_task(_ask(client, chat_id))
    await asyncio.sleep(0.3)
    assert [c["answering"] for c in (await client.get("/chats")).json()] == [True]
    await client.post(f"/chats/{chat_id}/stop")
    await asyncio.wait_for(first, 5)
    assert [c["answering"] for c in (await client.get("/chats")).json()] == [False]
