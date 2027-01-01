"""Moving Open WebUI's chats and ratings into laptop-backend (openwebui_import.py)."""

import uuid

from sqlalchemy import select

import models
import openwebui_import as imp

CHAT, Q, A1, A2, Q2, A3 = (str(uuid.uuid4()) for _ in range(6))


def node(id, parent, role, content, at, **extra):
    return {"id": id, "parentId": parent, "role": role, "content": content, "timestamp": at, **extra}


def history(current, *nodes):
    return {"history": {"currentId": current, "messages": {n["id"]: n for n in nodes}}}


def regenerated():
    return history(
        A2,
        node(Q, None, "user", "Price?", 100),
        node(A1, Q, "assistant", "Old answer", 100, model="fast-ai:latest"),
        node(A2, Q, "assistant", '<details type="reasoning">x</details>\nNew answer', 110,
             model="fast-ai:latest", followUps=["More?"],
             sources=[{"metadata": [{"source": "https://a.example", "title": "A"}, {"source": "https://a.example"}]},
                      {"metadata": [{"source": "notes.pdf"}]}]),
    )


def source(chat, updated=200, email="Ravi@Example.com"):
    return {"id": CHAT, "title": "Prices", "chat": chat, "pinned": False, "created_at": 90,
            "updated_at": updated, "email": email}


def test_regenerated_answer_becomes_an_earlier_version():
    question, answer = imp.convert(regenerated(), {A2: (-1, "wrong"), A1: (1, None)})
    assert question["content"] == "Price?"
    assert answer["content"] == "New answer"
    assert (answer["feedback"], answer["feedback_comment"]) == (-1, "wrong")
    assert [(v["content"], v["feedback"]) for v in answer["earlier_versions"]] == [("Old answer", 1)]
    assert answer["web_sources"] == [{"title": "A", "url": "https://a.example"}] and answer["web_searched"]
    assert answer["follow_ups"] == ["More?"]
    assert answer["created_at"] > question["created_at"]


def test_edited_question_keeps_the_earlier_wording():
    rows = imp.convert(history(
        A3,
        node(Q, None, "user", "Prise?", 100), node(A1, Q, "assistant", "What?", 101),
        node(Q2, None, "user", "Price?", 110), node(A3, Q2, "assistant", "100", 111),
    ), {})
    assert [r["content"] for r in rows] == ["Price?", "100"]
    assert [(v["question"], v["content"]) for v in rows[1]["earlier_versions"]] == [("Prise?", "What?")]


def test_unanswered_question_has_no_answer_row():
    rows = imp.convert(history(A1, node(Q, None, "user", "Hi", 1), node(A1, Q, "assistant", "", 2)), {})
    assert [r["role"] for r in rows] == ["user"]


async def messages(session):
    return (await session.execute(select(models.MessageModel).order_by(models.MessageModel.created_at))).scalars().all()


async def test_move_twice_then_leaves_a_used_chat_alone(session_maker):
    async with session_maker() as db:
        db.add(models.UserModel(email="ravi@example.com", name="Ravi", password_hash="!"))
        await db.commit()
        counts = await imp.move(db, [source(regenerated()), source(regenerated(), email="x@example.com")], {})
        await db.commit()
        assert counts["chats added"] == 1 and counts["chats skipped: no laptop-backend account"] == 1

    # Rated in laptop-frontend, then moved again: replaced, the rating stays.
    async with session_maker() as db:
        (await messages(db))[-1].feedback = 1
        await db.commit()
        assert (await imp.move(db, [source(regenerated(), updated=300)], {}))["chats updated"] == 1
        await db.commit()
        assert [m.feedback for m in await messages(db)] == [None, 1]

    # Used in laptop-frontend (a new updated_at): left as it is.
    async with session_maker() as db:
        chat = await db.get(models.UserChatModel, uuid.UUID(CHAT))
        assert chat.model_id == "fast-ai"
        chat.updated_at = chat.updated_at.replace(microsecond=1)
        await db.commit()
        counts = await imp.move(db, [source(regenerated(), updated=400)], {})
        assert counts["chats left alone: used or deleted in laptop-frontend"] == 1


async def test_files_and_knowledge_are_copied_once(session_maker, tmp_path):
    (tmp_path / "a_notes.md").write_text("notes")
    (tmp_path / "b_other.md").write_text("other")
    files = [{"id": i, "filename": "notes.md", "path": f"/app/uploads/{disk}", "meta": {}, "data": {"content": disk},
              "created_at": 100, "email": "Ravi@Example.com"}
             for i, disk in (("f-attached", "a_notes.md"), ("f-loose", "b_other.md"), ("f-gone", "missing.md"))]
    knowledge = [{"id": "k1", "name": "Manuals", "email": "ravi@example.com", "files": ["f-attached"]}]
    chat = regenerated()
    chat["files"] = [{"id": "f-attached"}]
    async with session_maker() as db:
        db.add(models.UserModel(email="ravi@example.com", name="Ravi", password_hash="!"))
        await db.commit()
        await imp.move(db, [source(chat)], {})
        counts, jobs = await imp.move_files(db, files, knowledge, [source(chat)], tmp_path)
        await db.commit()
        # The knowledge file goes to its chat and to the files chat; the loose one to the files chat.
        assert counts["documents added"] == 3 and counts["files skipped: not on disk"] == 1
        assert sum(map(len, jobs.values())) == 3
        documents = (await db.execute(select(models.ChatDocumentModel))).scalars().all()
        assert sorted(d.filename for d in documents) == ["notes (2).md", "notes.md", "notes.md"]
        [listed] = (await db.execute(select(models.CollectionDocumentModel))).scalars().all()
        assert listed.document_id in {d.id for d in documents}

        again, retries = await imp.move_files(db, files, knowledge, [source(chat)], tmp_path)
        assert again["documents added"] == 0 and again["collections added"] == 0
        assert sum(map(len, retries.values())) == 3  # still not embedded, so tried again
