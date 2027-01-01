import models
import usage


async def ask(client, chat_id, text):
    return (await client.post(f"/chats/{chat_id}/messages", json={"content": text})).json()


async def test_usage_needs_a_session_and_kpi_an_admin(client, signed_in):
    assert (await client.get("/admin/kpi")).status_code == 403
    client.cookies.clear()
    assert (await client.get("/usage")).status_code == 401


async def test_counts_are_my_own_and_the_kpi_page_has_everyones(
        client, signed_in, chain, vector_store, web, sign_in, make_client, session_maker):
    chat_id = (await client.post("/chats", json={"model_id": "llama3.2"})).json()["id"]
    answer = await ask(client, chat_id, "Capital of France?")
    await client.put(f"/chats/{chat_id}/messages/{answer['id']}/feedback", json={"rating": 1})
    chain.reply = "I couldn’t find this in your documents or on the web."
    await ask(client, chat_id, "And of Atlantis?")

    async with await make_client() as other:
        other_id = await sign_in(other, "meera@example.com", "Meera")
        chain.reply = "Test reply"
        theirs = (await other.post("/chats", json={"model_id": "llama3.2"})).json()["id"]
        await ask(other, theirs, "Hello")

        mine = (await client.get("/usage")).json()
        assert (mine["questions"], mine["answers"], mine["unanswered"], mine["likes"], mine["chats"]) == (2, 2, 1, 1, 1)
        assert mine["active_users"] == 1 and [d["questions"] for d in mine["by_day"]] == [2]
        assert mine["by_model"][0]["answers"] == 2

        async with session_maker() as session:
            (await session.get(models.UserModel, __import__("uuid").UUID(other_id))).role = "admin"
            await session.commit()
        everyone = (await other.get("/admin/kpi?days=7")).json()
        assert (everyone["questions"], everyone["active_users"], everyone["days"]) == (3, 2, 7)


async def test_a_model_with_and_without_its_latest_tag_is_one_row(session_maker):
    async with session_maker() as db:
        user = models.UserModel(email="m@example.com", name="M", password_hash="!")
        db.add(user)
        await db.flush()
        for model_id in ("fast-ai", "fast-ai:latest"):
            chat = models.UserChatModel(user_id=user.id, title="t", model_id=model_id)
            db.add(chat)
            await db.flush()
            db.add(models.MessageModel(chat_id=chat.id, user_id=user.id, role="assistant", content="a"))
        await db.commit()
        report = await usage.report(db, 30, user.id)
    assert [(m.model_id, m.answers) for m in report.by_model] == [("fast-ai", 2)]
