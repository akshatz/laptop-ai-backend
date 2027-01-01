"""Collections: a chat also searches the chunks of the documents in the collections it picked."""


async def _chat(client):
    return (await client.post("/chats", json={"title": "New Chat", "model_id": "llama3.2"})).json()["id"]


async def _document(client, chat_id):
    result = await client.post(f"/chats/{chat_id}/documents", json={"documents": [{"text": "The boiler code is 4711."}]})
    return result.json()["documents"][0]


async def _collection(client, *documents):
    created = (await client.post("/collections", json={"name": "House"})).json()
    result = await client.put(f"/collections/{created['id']}/documents",
                              json={"document_ids": [d["id"] for d in documents]})
    assert result.status_code == 200
    return result.json()


async def test_picked_collection_is_searched(client, signed_in, vector_store, chain):
    source = await _chat(client)
    document = await _document(client, source)
    collection = await _collection(client, document)
    assert [d["filename"] for d in collection["documents"]] == [document["filename"]]
    other = await _chat(client)
    picked = await client.put(f"/chats/{other}/collections", json={"collection_ids": [collection["id"]]})
    assert picked.json()["collection_ids"] == [collection["id"]]

    await client.post(f"/chats/{other}/messages", json={"content": "Boiler code?"})
    expr = vector_store.searches[-1]["expr"]
    assert f'chat_id == "{other}"' in expr and source in expr and document["filename"] in expr


async def test_deleted_document_is_not_searched(client, signed_in, vector_store, chain):
    source = await _chat(client)
    document = await _document(client, source)
    collection = await _collection(client, document)
    assert (await client.delete(f"/documents/{document['id']}")).status_code == 204
    other = await _chat(client)
    await client.put(f"/chats/{other}/collections", json={"collection_ids": [collection["id"]]})
    await client.post(f"/chats/{other}/messages", json={"content": "Boiler code?"})
    assert vector_store.searches[-1]["expr"] == f'chat_id == "{other}"'


async def test_only_the_owner_changes_it(client, signed_in, sign_in, make_client, vector_store):
    collection = await _collection(client, await _document(client, await _chat(client)))
    async with await make_client() as other:
        await sign_in(other, "meera@example.com")
        seen = (await other.get("/collections")).json()
        assert seen[0]["name"] == "House" and seen[0]["can_edit"] is False
        url = f"/collections/{collection['id']}"
        assert (await other.put(url + "/documents", json={"document_ids": []})).status_code == 404
        assert (await other.delete(url)).status_code == 404
    assert (await client.delete(url)).status_code == 204
    assert (await client.get("/collections")).json() == []
