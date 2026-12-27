import hashlib
import io
import uuid

import pytest
from docx import Document as DocxDocument


def minimal_pdf(text: str) -> bytes:
    """A one-page PDF with a text layer, built by hand (no PDF writer needed)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def docx_bytes(paragraph: str, cell: str) -> bytes:
    doc = DocxDocument()
    doc.add_paragraph(paragraph)
    doc.add_table(rows=1, cols=1).rows[0].cells[0].text = cell
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture
async def chat_id(client, signed_in):
    return (await client.post("/chats", json={})).json()["id"]


async def test_upload_pdf_docx_and_text(client, chat_id, vector_store):
    files = [
        ("files", ("menu.pdf", minimal_pdf("Paneer tikka 250"), "application/pdf")),
        ("files", ("notes.docx", docx_bytes("Meeting on Friday", "Budget 5000"),
                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("list.txt", b"milk, bread", "text/plain")),
    ]
    response = await client.post(f"/chats/{chat_id}/files", files=files)

    assert response.status_code == 201
    assert response.json()["documents_ingested"] == 3
    assert [(d["filename"], d["version"], d["status"]) for d in response.json()["documents"]] == [
        ("menu.pdf", 1, "embedding"), ("notes.docx", 1, "embedding"), ("list.txt", 1, "embedding")]
    # The embedding ran as a background task after the response.
    assert {d["status"] for d in (await client.get("/documents")).json()} == {"ready"}
    texts = [d.page_content for d in vector_store.added]
    assert "Paneer tikka 250" in texts[0]
    assert "Meeting on Friday" in texts[1] and "Budget 5000" in texts[1]
    assert texts[2] == "milk, bread"
    assert {d.metadata["chat_id"] for d in vector_store.added} == {chat_id}
    assert [d.metadata["source"] for d in vector_store.added] == ["menu.pdf", "notes.docx", "list.txt"]


async def test_documents_lists_and_opens_your_own(client, chat_id, vector_store, sign_in, make_client):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("list.txt", b"milk, bread", "text/plain"))])
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "pasted words"}]})

    docs = (await client.get("/documents")).json()
    assert [d["filename"] for d in docs] == ["Pasted text 1.txt", "list.txt"]
    assert docs[1]["chat_id"] == chat_id and docs[1]["chat_title"] == "New Chat"
    assert docs[1]["size_bytes"] == 11 and docs[1]["chunks"] == 1 and "data" not in docs[1]
    assert docs[1]["sha256"] == hashlib.sha256(b"milk, bread").hexdigest()

    opened = await client.get(f"/documents/{docs[1]['id']}/file")
    assert opened.status_code == 200 and opened.content == b"milk, bread"
    assert opened.headers["content-disposition"].startswith("inline;")
    assert opened.headers["x-content-type-options"] == "nosniff"

    # Someone else's own list stays empty, and they can't add to this chat.
    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.get("/documents")).json() == []
        response = await other.post(f"/chats/{chat_id}/files", files=[("files", ("x.txt", b"x", "text/plain"))])
        assert response.status_code == 404


async def test_html_is_served_as_plain_text(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("page.html", b"<p>Hi</p><script>alert(1)</script>", "text/html"))])
    doc_id = (await client.get("/documents")).json()[0]["id"]
    opened = await client.get(f"/documents/{doc_id}/file")
    assert opened.headers["content-type"].startswith("text/plain")


async def test_unsupported_or_empty_files_add_nothing(client, chat_id, vector_store):
    good = ("files", ("ok.txt", b"fine", "text/plain"))
    response = await client.post(f"/chats/{chat_id}/files", files=[good, ("files", ("clip.mp4", b"\x00", "video/mp4"))])
    assert response.status_code == 400 and "unsupported file type" in response.json()["detail"]
    response = await client.post(f"/chats/{chat_id}/files", files=[("files", ("empty.txt", b"  ", "text/plain"))])
    assert response.status_code == 400 and "no text found" in response.json()["detail"]
    response = await client.post(f"/chats/{chat_id}/files", files=[("files", ("bad.pdf", b"not a pdf", "application/pdf"))])
    assert response.status_code == 400
    assert vector_store.added == [] and (await client.get("/documents")).json() == []


async def test_upload_limits(client, chat_id, vector_store, monkeypatch):
    from routers import chats

    six = [("files", (f"{i}.txt", b"x", "text/plain")) for i in range(6)]
    assert (await client.post(f"/chats/{chat_id}/files", files=six)).status_code == 400
    monkeypatch.setattr(chats, "MAX_FILE_BYTES", 10)
    big = [("files", ("big.txt", b"x" * 11, "text/plain"))]
    assert (await client.post(f"/chats/{chat_id}/files", files=big)).status_code == 413


async def test_milvus_failure_marks_the_document_failed(client, chat_id, vector_store):
    vector_store.add_error = RuntimeError("milvus down")
    response = await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"text", "text/plain"))])
    assert response.status_code == 201 and response.json()["documents"][0]["status"] == "embedding"
    [doc] = (await client.get("/documents")).json()
    assert doc["status"] == "failed" and doc["error"] == "milvus down" and doc["chunks"] == 0

    # A failed copy doesn't count as a duplicate: uploading it again is embedded again.
    vector_store.add_error = None
    again = await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"text", "text/plain"))])
    assert again.json()["documents"][0]["status"] == "embedding"
    assert [d["status"] for d in (await client.get("/documents")).json()] == ["ready", "failed"]


async def test_same_content_again_is_a_duplicate(client, chat_id, vector_store):
    first = (await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"same", "text/plain"))])).json()
    # Renamed copy of the same bytes, plus the same text pasted.
    second = (await client.post(f"/chats/{chat_id}/files", files=[("files", ("copy.txt", b"same", "text/plain"))])).json()
    pasted = (await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "same"}]})).json()

    assert second["documents_ingested"] == 0 and pasted["documents_ingested"] == 0
    assert second["documents"][0] == {**first["documents"][0], "status": "duplicate"}
    assert len(vector_store.added) == 1 and len((await client.get("/documents")).json()) == 1


async def test_changed_file_with_the_same_name_is_a_new_version(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    response = await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 15", "text/plain"))])

    assert response.json()["documents"][0]["version"] == 2
    assert vector_store.deleted == [f'chat_id == "{chat_id}" and source == "menu.txt"']
    docs = (await client.get("/documents")).json()
    assert [(d["version"], d["status"]) for d in docs] == [(2, "ready"), (1, "replaced")]


async def test_pasted_texts_are_not_versions_of_each_other(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "one"}]})
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "two"}]})
    assert vector_store.deleted == []
    assert [(d["version"], d["status"]) for d in (await client.get("/documents")).json()] == [(1, "ready"), (1, "ready")]


async def test_documents_in_other_chats_are_not_duplicates(client, chat_id, vector_store):
    other_chat = (await client.post("/chats", json={})).json()["id"]
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"same", "text/plain"))])
    response = await client.post(f"/chats/{other_chat}/files", files=[("files", ("a.txt", b"same", "text/plain"))])
    assert response.json()["documents"][0] == {**response.json()["documents"][0], "version": 1, "status": "embedding"}


async def test_documents_need_a_session(client):
    assert (await client.get("/documents")).status_code == 401
    assert (await client.get(f"/documents/{uuid.uuid4()}/file")).status_code == 401


async def test_everyone_sees_and_opens_all_documents(client, signed_in, chat_id, vector_store, session_maker, sign_in, make_client):
    from sqlalchemy import update
    import models

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("ravi.txt", b"ravi's list", "text/plain"))])
    [ravis] = (await client.get("/documents?all=true")).json()
    assert ravis["owner_name"] == "Ravi" and ravis["mine"] is True and ravis["chat_id"] == chat_id

    async with await make_client() as other:
        meera = await sign_in(other, "meera@example.com", "Meera")
        meeras_chat = (await other.post("/chats", json={})).json()["id"]
        await other.post(f"/chats/{meeras_chat}/files", files=[("files", ("meera.txt", b"meera's list", "text/plain"))])

        # Her own list is still only hers; the everyone list has both, newest first.
        assert [d["filename"] for d in (await other.get("/documents")).json()] == ["meera.txt"]
        hers, his = (await other.get("/documents?all=true")).json()
        assert (hers["filename"], hers["mine"], hers["chat_id"], hers["chat_title"], hers["owner_email"]) == (
            "meera.txt", True, meeras_chat, "New Chat", "meera@example.com")
        # Someone else's document comes with the owner's name, but not their chat or email.
        assert (his["filename"], his["owner_name"], his["owner_id"], his["mine"]) == ("ravi.txt", "Ravi", signed_in, False)
        assert his["chat_id"] is None and his["chat_title"] is None and his["owner_email"] is None
        assert "data" not in his

        opened = await other.get(f"/documents/{his['id']}/file")
        assert opened.status_code == 200 and opened.content == b"ravi's list"
        # Seeing it doesn't let her delete it, or get into the chat it is in.
        assert (await other.delete(f"/documents/{his['id']}")).status_code == 404
        assert (await other.get(f"/chats/{chat_id}/messages")).status_code == 404
        assert len((await client.get("/documents")).json()) == 1

        # Admins also get the chat and the owner's email.
        async with session_maker() as session:
            await session.execute(update(models.UserModel).where(models.UserModel.id == uuid.UUID(meera)).values(role="admin"))
            await session.commit()
        his = (await other.get("/documents?all=true")).json()[1]
        assert (his["chat_id"], his["chat_title"], his["owner_email"], his["mine"]) == (
            chat_id, "New Chat", "ravi@example.com", False)


async def test_deleted_documents_are_hidden_from_everyone_else(client, chat_id, vector_store, sign_in, make_client):
    await client.post(f"/chats/{chat_id}/files", files=[
        ("files", ("a.txt", b"one", "text/plain")), ("files", ("b.txt", b"two", "text/plain"))])
    ids = {d["filename"]: d["id"] for d in (await client.get("/documents")).json()}

    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert {d["filename"] for d in (await other.get("/documents?all=true")).json()} == {"a.txt", "b.txt"}

        # A deleted document leaves the list and no longer opens for others; its owner still
        # opens it from Deleted.
        assert (await client.delete(f"/documents/{ids['a.txt']}")).status_code == 204
        assert [d["filename"] for d in (await other.get("/documents?all=true")).json()] == ["b.txt"]
        assert (await other.get(f"/documents/{ids['a.txt']}/file")).status_code == 404
        assert (await client.get(f"/documents/{ids['a.txt']}/file")).status_code == 200

        # The same for the documents of a deleted chat.
        assert (await client.delete(f"/chats/{chat_id}")).status_code == 204
        assert (await other.get("/documents?all=true")).json() == []
        assert (await other.get(f"/documents/{ids['b.txt']}/file")).status_code == 404
        assert (await client.get(f"/documents/{ids['b.txt']}/file")).status_code == 200

        # Restored, it is back for everyone.
        assert (await client.post(f"/chats/{chat_id}/restore")).status_code == 200
        assert [d["filename"] for d in (await other.get("/documents?all=true")).json()] == ["b.txt"]
        assert (await other.get(f"/documents/{ids['b.txt']}/file")).status_code == 200


async def test_delete_your_document_removes_its_chunks(client, chat_id, vector_store, sign_in, make_client):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    [doc] = (await client.get("/documents")).json()

    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.delete(f"/documents/{doc['id']}")).status_code == 404

    assert (await client.delete(f"/documents/{doc['id']}")).status_code == 204
    assert vector_store.deleted == [f'chat_id == "{chat_id}" and source == "menu.txt"']
    assert (await client.get("/documents")).json() == []
    assert (await client.delete(f"/documents/{doc['id']}")).status_code == 404


async def test_deleting_an_older_version_leaves_milvus_alone(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 15", "text/plain"))])
    vector_store.deleted.clear()
    old = [d for d in (await client.get("/documents")).json() if d["status"] == "replaced"][0]

    assert (await client.delete(f"/documents/{old['id']}")).status_code == 204
    assert vector_store.deleted == []
    assert [(d["version"], d["status"]) for d in (await client.get("/documents")).json()] == [(2, "ready")]


async def test_deleting_a_pasted_text_keeps_its_namesake(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "one"}]})
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "two"}]})
    first = (await client.get("/documents")).json()[1]
    vector_store.added.clear()

    assert (await client.delete(f"/documents/{first['id']}")).status_code == 204
    # Both share the name "Pasted text 1.txt", so the other one is embedded again.
    assert [d.page_content for d in vector_store.added] == ["two"]


async def test_delete_refused_while_embedding_or_when_milvus_fails(client, chat_id, vector_store, session_maker, monkeypatch):
    from sqlalchemy import update
    import models

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"text", "text/plain"))])
    [doc] = (await client.get("/documents")).json()
    async with session_maker() as session:
        await session.execute(update(models.ChatDocumentModel).values(status="embedding"))
        await session.commit()
    assert (await client.delete(f"/documents/{doc['id']}")).status_code == 409

    async with session_maker() as session:
        await session.execute(update(models.ChatDocumentModel).values(status="ready"))
        await session.commit()
    def broken(ids=None, expr=None):
        raise RuntimeError("milvus down")
    monkeypatch.setattr(vector_store, "delete", broken)
    assert (await client.delete(f"/documents/{doc['id']}")).status_code == 502
    assert len((await client.get("/documents")).json()) == 1


async def test_admins_can_delete_anyones_document(client, chat_id, vector_store, session_maker, sign_in, make_client):
    from sqlalchemy import update
    import models

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("ravi.txt", b"ravi's list", "text/plain"))])
    [doc] = (await client.get("/documents")).json()
    async with await make_client() as other:
        meera = await sign_in(other, "meera@example.com", "Meera")
        async with session_maker() as session:
            await session.execute(update(models.UserModel).where(models.UserModel.id == uuid.UUID(meera)).values(role="admin"))
            await session.commit()
        assert (await other.delete(f"/documents/{doc['id']}")).status_code == 204
    assert (await client.get("/documents")).json() == []


async def test_delete_chat_with_its_messages_and_documents(client, chat_id, vector_store, sign_in, make_client):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("a.txt", b"text", "text/plain"))])

    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.delete(f"/chats/{chat_id}")).status_code == 404

    assert (await client.delete(f"/chats/{chat_id}")).status_code == 204
    assert vector_store.deleted == [f'chat_id == "{chat_id}"']
    assert (await client.get("/chats")).json() == []
    assert (await client.get("/documents")).json() == []
    assert (await client.get(f"/chats/{chat_id}/messages")).status_code == 404


async def test_pictures_get_a_description_and_ocr_text(client, chat_id, vector_store, monkeypatch):
    import file_text

    async def describe(name, data):
        return "A screenshot of an electricity bill."
    monkeypatch.setattr(file_text, "ocr_image", lambda data: "Total Rs 1,240 due 20 Nov")
    monkeypatch.setattr(file_text, "describe_image", describe)

    response = await client.post(f"/chats/{chat_id}/files", files=[("files", ("bill.png", b"\x89PNG fake", "image/png"))])
    assert response.status_code == 201
    [doc] = (await client.get("/documents")).json()
    assert doc["status"] == "ready" and doc["filename"] == "bill.png"
    assert [d.page_content for d in vector_store.added] == [
        "Description of the picture bill.png: A screenshot of an electricity bill.\n\n"
        "Text in the picture (OCR):\nTotal Rs 1,240 due 20 Nov"]


async def test_picture_keeps_ocr_text_when_the_vision_model_fails(client, chat_id, vector_store, monkeypatch):
    import file_text

    async def down(name, data):
        raise RuntimeError("ollama down")
    monkeypatch.setattr(file_text, "ocr_image", lambda data: "Total Rs 1,240")
    monkeypatch.setattr(file_text, "describe_image", down)

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("bill.png", b"\x89PNG fake", "image/png"))])
    assert [d.page_content for d in vector_store.added] == ["Text in the picture (OCR):\nTotal Rs 1,240"]


async def test_picture_fails_when_nothing_can_read_it(client, chat_id, vector_store, monkeypatch):
    import file_text

    async def down(name, data):
        raise RuntimeError("ollama down")
    monkeypatch.setattr(file_text, "ocr_image", lambda data: "")
    monkeypatch.setattr(file_text, "describe_image", down)

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("dog.jpg", b"\xff\xd8 fake", "image/jpeg"))])
    [doc] = (await client.get("/documents")).json()
    assert doc["status"] == "failed" and doc["error"] == "ollama down"


async def test_deleted_chat_goes_to_trash_and_comes_back(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    assert (await client.delete(f"/chats/{chat_id}")).status_code == 204

    trash = (await client.get("/trash")).json()
    assert trash["purge_after_days"] == 30
    assert [(c["id"], c["documents"]) for c in trash["chats"]] == [(chat_id, 1)]
    assert trash["documents"] == []  # documents of a deleted chat come back with it

    vector_store.added.clear()
    restored = await client.post(f"/chats/{chat_id}/restore")
    assert restored.status_code == 200 and restored.json()["id"] == chat_id
    assert [c["id"] for c in (await client.get("/chats")).json()] == [chat_id]
    # Its document is embedded again from the stored original.
    assert [d.page_content for d in vector_store.added] == ["Tea 10"]
    assert [d["status"] for d in (await client.get("/documents")).json()] == ["ready"]
    assert (await client.get("/trash")).json()["chats"] == []
    assert (await client.post(f"/chats/{chat_id}/restore")).status_code == 404


async def test_deleted_document_goes_to_trash_and_comes_back(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    [doc] = (await client.get("/documents")).json()
    await client.delete(f"/documents/{doc['id']}")
    assert [d["filename"] for d in (await client.get("/trash")).json()["documents"]] == ["menu.txt"]

    vector_store.added.clear()
    restored = await client.post(f"/documents/{doc['id']}/restore")
    assert restored.status_code == 200 and restored.json()["status"] == "embedding"
    assert [d.page_content for d in vector_store.added] == ["Tea 10"]
    assert [d["status"] for d in (await client.get("/documents")).json()] == ["ready"]


async def test_restored_old_version_does_not_replace_the_newer_one(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    [v1] = (await client.get("/documents")).json()
    await client.delete(f"/documents/{v1['id']}")
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 15", "text/plain"))])
    vector_store.added.clear()

    restored = (await client.post(f"/documents/{v1['id']}/restore")).json()
    assert restored["status"] == "replaced" and vector_store.added == []
    assert [(d["version"], d["status"]) for d in (await client.get("/documents")).json()] == [(2, "ready"), (1, "replaced")]


async def test_document_of_a_deleted_chat_is_restored_with_the_chat(client, chat_id, vector_store):
    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    [doc] = (await client.get("/documents")).json()
    await client.delete(f"/documents/{doc['id']}")
    await client.delete(f"/chats/{chat_id}")
    assert (await client.post(f"/documents/{doc['id']}/restore")).status_code == 409


async def test_trash_is_private_and_purged_after_30_days(client, chat_id, vector_store, session_maker, sign_in, make_client):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select, update
    import models

    await client.delete(f"/chats/{chat_id}")
    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.get("/trash")).json()["chats"] == []
        assert (await other.post(f"/chats/{chat_id}/restore")).status_code == 404

    async with session_maker() as session:
        await session.execute(update(models.UserChatModel).values(
            deleted_at=datetime.now(timezone.utc) - timedelta(days=31)))
        await session.commit()
    assert (await client.get("/trash")).json()["chats"] == []
    async with session_maker() as session:
        assert (await session.execute(select(models.UserChatModel))).scalars().all() == []


async def test_delete_a_deleted_chat_for_good(client, chat_id, chain, vector_store, session_maker, sign_in, make_client):
    from sqlalchemy import select
    import models

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain"))])
    await client.post(f"/chats/{chat_id}/messages", json={"content": "What does tea cost?"})
    live_chat = (await client.post("/chats", json={})).json()["id"]
    await client.delete(f"/chats/{chat_id}")
    vector_store.deleted.clear()

    # Only a chat that is already in Deleted: a live one, or someone else's, is a 404.
    assert (await client.delete(f"/trash/chats/{live_chat}")).status_code == 404
    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.delete(f"/trash/chats/{chat_id}")).status_code == 404
    assert [c["id"] for c in (await client.get("/trash")).json()["chats"]] == [chat_id]
    assert vector_store.deleted == []

    # If Milvus can't be reached, nothing is removed.
    def broken(ids=None, expr=None):
        raise RuntimeError("milvus down")
    working = vector_store.delete
    vector_store.delete = broken
    assert (await client.delete(f"/trash/chats/{chat_id}")).status_code == 502
    vector_store.delete = working
    assert [c["id"] for c in (await client.get("/trash")).json()["chats"]] == [chat_id]

    # Gone for good: its chunks, the chat, its messages and the stored originals.
    assert (await client.delete(f"/trash/chats/{chat_id}")).status_code == 204
    assert vector_store.deleted == [f'chat_id == "{chat_id}"']
    assert (await client.get("/trash")).json()["chats"] == []
    assert (await client.post(f"/chats/{chat_id}/restore")).status_code == 404
    async with session_maker() as session:
        assert [str(c.id) for c in (await session.execute(select(models.UserChatModel))).scalars().all()] == [live_chat]
        assert (await session.execute(select(models.MessageModel))).scalars().all() == []
        assert (await session.execute(select(models.ChatDocumentModel))).scalars().all() == []


async def test_delete_a_deleted_document_for_good(client, chat_id, vector_store, session_maker, sign_in, make_client):
    from sqlalchemy import select
    import models

    await client.post(f"/chats/{chat_id}/files", files=[("files", ("menu.txt", b"Tea 10", "text/plain")),
                                                       ("files", ("list.txt", b"milk", "text/plain"))])
    docs = {d["filename"]: d["id"] for d in (await client.get("/documents")).json()}
    await client.delete(f"/documents/{docs['menu.txt']}")
    vector_store.deleted.clear()

    # A live document, or someone else's, is a 404.
    assert (await client.delete(f"/trash/documents/{docs['list.txt']}")).status_code == 404
    async with await make_client() as other:
        await sign_in(other, "meera@example.com", "Meera")
        assert (await other.delete(f"/trash/documents/{docs['menu.txt']}")).status_code == 404
    assert [d["filename"] for d in (await client.get("/trash")).json()["documents"]] == ["menu.txt"]
    assert vector_store.deleted == []

    def broken(ids=None, expr=None):
        raise RuntimeError("milvus down")
    working = vector_store.delete
    vector_store.delete = broken
    assert (await client.delete(f"/trash/documents/{docs['menu.txt']}")).status_code == 502
    vector_store.delete = working
    assert [d["filename"] for d in (await client.get("/trash")).json()["documents"]] == ["menu.txt"]

    # Gone for good: its chunks and the stored original, not even its owner can open it any more.
    assert (await client.delete(f"/trash/documents/{docs['menu.txt']}")).status_code == 204
    assert vector_store.deleted == [f'chat_id == "{chat_id}" and source == "menu.txt"']
    assert (await client.get("/trash")).json()["documents"] == []
    assert (await client.get(f"/documents/{docs['menu.txt']}/file")).status_code == 404
    assert (await client.post(f"/documents/{docs['menu.txt']}/restore")).status_code == 404
    async with session_maker() as session:
        left = (await session.execute(select(models.ChatDocumentModel))).scalars().all()
        assert [d.filename for d in left] == ["list.txt"]
    # The chat and its other document are untouched.
    assert [d["filename"] for d in (await client.get("/documents")).json()] == ["list.txt"]


async def test_deleting_a_document_for_good_keeps_a_live_namesakes_chunks(client, chat_id, vector_store):
    # Both pasted texts are called "Pasted text 1.txt", and chunks carry only the chat and that name.
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "one"}]})
    await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "two"}]})
    first = (await client.get("/documents")).json()[1]
    await client.delete(f"/documents/{first['id']}")
    vector_store.deleted.clear()

    assert (await client.delete(f"/trash/documents/{first['id']}")).status_code == 204
    assert vector_store.deleted == []  # "two" is still live under that name
    assert [d["filename"] for d in (await client.get("/documents")).json()] == ["Pasted text 1.txt"]
