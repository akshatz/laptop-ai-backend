import json
from datetime import datetime, timezone

import httpx
import pytest

import market_data
import routers.chats

SOURCE = {"title": "Market data: Bharat Electronics Limited (BEL.NS)", "url": "https://finance.yahoo.com/quote/BEL.NS",
          "content": "BEL closing price on 2026-12-28: 409.6.", "published": "2026-12-28"}


@pytest.mark.parametrize("question, expected", [
    ("What is the prediction of BEL over next 5 years?", ["BEL"]),
    ("Sensex and Nifty 50 today?", ["SENSEX", "NIFTY"]),
    ("Should I buy TCS or INFY on NSE?", ["TCS", "INFY"]),
    ("SHARE PRICE TODAY", []),
])
def test_symbols(question, expected):
    assert market_data.symbols(question) == expected


def test_company_name():
    assert market_data.company_name("What is the share price of Tata Motors?") == "Tata Motors"
    assert market_data.company_name("How is Infosys stock doing?") == "Infosys"


@pytest.mark.parametrize("day, exchange, utc_hour, label", [
    ("2026-12-28", "NSE", 6, "latest price"),    # 11:30 IST, trading
    ("2026-12-28", "NSE", 11, "closing price"),  # 16:30 IST
    ("2026-12-24", "NSE", 6, "closing price"),   # an earlier day
    ("2026-12-28", "US", 18, "latest price"),
    ("2026-12-28", "US", 22, "closing price"),
])
def test_price_label(day, exchange, utc_hour, label):
    now = datetime(2026, 12, 28, utc_hour, tzinfo=timezone.utc)
    assert market_data.price_label(day, exchange, now) == label


async def test_off_without_a_key_and_for_other_questions(monkeypatch):
    monkeypatch.setattr(market_data, "API_KEY", "")
    assert await market_data.lookup("BEL share price?") == []
    monkeypatch.setattr(market_data, "API_KEY", "key")
    assert await market_data.lookup("How do I make paneer tikka?") == []


def _server(monkeypatch, handler):
    monkeypatch.setattr(market_data, "API_KEY", "key")
    real = httpx.AsyncClient
    monkeypatch.setattr(market_data.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def _reply(value):
    body = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(value)}]}}
    return httpx.Response(200, text=f"event: message\ndata: {json.dumps(body)}\n\n")


async def test_lookup_calls_the_tools_with_the_key(monkeypatch):
    calls = []

    def handler(request):
        assert request.headers["authorization"] == "Bearer key"
        params = json.loads(request.content)["params"]
        calls.append(params["name"])
        return _reply({
            "get_quote": {"symbol": "BEL.NS", "name": "Bharat Electronics Limited", "date": "2026-12-28", "close": 409.6},
            "get_recommendation": {"text": "BUY: trend up.", "note": "Not investment advice."},
        }[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("Should I buy it?", previous="BEL share price?")

    assert calls == ["get_quote", "get_recommendation"]
    assert "409.6" in source["content"] and "BUY" in source["content"]


async def test_a_failing_server_gives_nothing(monkeypatch):
    _server(monkeypatch, lambda request: httpx.Response(401))
    assert await market_data.lookup("BEL share price?") == []


async def test_a_price_question_is_answered_from_market_data_without_the_web(
        client, signed_in, chain, vector_store, web, monkeypatch):
    async def lookup(question, previous=None):
        return [SOURCE]

    monkeypatch.setattr(market_data, "lookup", lookup)
    chat_id = (await client.post("/chats", json={})).json()["id"]

    response = await client.post(f"/chats/{chat_id}/messages", json={"content": "BEL share price?"})

    assert web.decisions == [] and web.queries == []
    assert chain.calls == []  # the figures are the answer; the model isn't asked
    assert response.json()["content"] == f"{SOURCE['content']} [1]"
    assert response.json()["web_sources"][0]["url"] == SOURCE["url"]


async def test_a_forecast_question_also_searches_the_web(client, signed_in, chain, vector_store, web, monkeypatch):
    async def lookup(question, previous=None):
        return [SOURCE]

    monkeypatch.setattr(market_data, "lookup", lookup)
    web.needed = True
    chain.reply = f"A broker expects 700 [2].\n\n{routers.chats.NO_SOURCES_REPLY}"
    chat_id = (await client.post("/chats", json={})).json()["id"]

    response = await client.post(f"/chats/{chat_id}/messages", json={"content": "BEL over next 5 years?"})

    assert response.json()["content"] == f"{SOURCE['content']} [1]\n\nA broker expects 700 [2]."

    assert web.queries == ["BEL over next 5 years?"] and "409.6" in chain.calls[0]["context"]
