import json

import httpx

import market_data
import stock_csv


def _server(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        if params["name"] == "search_stocks":
            found = [{"symbol": "BEL"}] if params["arguments"]["query"] == "Bharat Electronics" else []
            result = {"result": found}
        else:
            result = {"action": "BUY"}
        body = {"result": {"structuredContent": result, "content": []}}
        return httpx.Response(200, text=f"data: {json.dumps(body)}")

    real = httpx.AsyncClient
    monkeypatch.setattr(market_data, "API_KEY", "test-key")
    monkeypatch.setattr(stock_csv.httpx, "AsyncClient",
                        lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))


async def _upload(client, text):
    return await client.post("/stocks/recommendations", files={"file": ("s.csv", text.encode(), "text/csv")})


async def test_adds_a_recommendation_column(client, signed_in, monkeypatch):
    _server(monkeypatch)
    response = await _upload(client, "company,qty\nBharat Electronics,5\nNo Such Co,1\n")

    assert response.status_code == 200
    assert response.text.splitlines() == [
        "company,qty,recommendation", "Bharat Electronics,5,BUY", "No Such Co,1,not found"]


async def test_a_csv_without_a_stock_column_is_refused(client, signed_in, monkeypatch):
    _server(monkeypatch)
    response = await _upload(client, "qty\n5\n")

    assert response.status_code == 400 and "symbol" in response.json()["detail"]
