import json

import httpx
import pytest

import market_data
import mcp_mock
import stock_csv


def _server(monkeypatch, refuse=0):
    """`refuse`: how many tool calls are answered 429 first."""
    refused = []

    def handler(request):
        if len(refused) < refuse:
            refused.append(request)
            return httpx.Response(429)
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
    monkeypatch.setattr(market_data.httpx, "AsyncClient",
                        lambda **kwargs: real(transport=mcp_mock.transport(handler), **kwargs))


async def _upload(client, text):
    return await client.post("/stocks/recommendations", files={"file": ("s.csv", text.encode(), "text/csv")})


async def test_adds_a_recommendation_column(client, signed_in, monkeypatch):
    _server(monkeypatch)
    response = await _upload(client, "company,qty\nBharat Electronics,5\nNo Such Co,1\n")

    assert response.status_code == 200
    assert response.text.splitlines() == [
        "company,qty,recommendation", "Bharat Electronics,5,BUY", "No Such Co,1,not found"]


@pytest.mark.parametrize("refusals, expected", [(1, ["BUY", "BUY"]), (2, ["not available", "BUY"])])
async def test_a_rate_limit_is_waited_out_once_per_row(monkeypatch, refusals, expected):
    _server(monkeypatch, refuse=refusals)
    monkeypatch.setattr(stock_csv, "RATE_LIMIT_WAIT", 0)
    result = await stock_csv.add_recommendations(b"symbol\nBEL\nTCS\n")

    assert [line.split(",")[1] for line in result.splitlines()[1:]] == expected


async def test_a_csv_without_a_stock_column_is_refused(client, signed_in, monkeypatch):
    _server(monkeypatch)
    response = await _upload(client, "qty\n5\n")

    assert response.status_code == 400 and "symbol" in response.json()["detail"]
