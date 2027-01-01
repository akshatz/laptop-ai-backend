import json
from datetime import date, datetime, timezone

import httpx
import pytest
from langchain_core.documents import Document

import answer_chart
import chart_figures
import answer_chart
import market_data
from routers import chats
import mcp_mock
import routers.chats
import web_search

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
                        lambda **kw: real(transport=mcp_mock.transport(handler), **kw))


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
    assert await market_data.lookup("What is BEL closing price?")


async def test_a_day_high_question_gets_that_days_range(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        return _reply({
            "get_quote": {"symbol": "^BSESN", "name": "SENSEX", "date": "2027-01-01", "close": 82175.54},
            "get_recommendation": {"text": "BUY: trend up.", "note": "Not investment advice."},
            "get_price_history": [{"date": "2027-01-01", "close": 82175.54, "high": 82373.7, "low": 81782.66}],
        }[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What was the today's sensex's high ?")

    assert "day's high 82373.7, day's low 81782.66" in source["content"]
    assert not market_data.asks_day_range("Sensex 52 week high")


async def test_a_will_it_rise_question_gets_no_buy_label(monkeypatch):
    question = "Will Bharat Electronics Limited's stock price continue to rise?"

    def handler(request):
        params = json.loads(request.content)["params"]
        return _reply({
            "search_stocks": [{"symbol": "BEL"}],
            "get_quote": {"symbol": "BEL.NS", "name": "Bharat Electronics Limited", "date": "2027-01-01",
                          "close": 404.75},
            "get_recommendation": {"text": "50-day closing high 426.90, low 362.00. BUY: trend up.",
                                   "note": "Not investment advice."},
            "get_price_history": [{"date": "2027-01-01", "close": 404.75}],
        }[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup(question)

    assert "426.90" in source["content"] and "BUY" not in source["content"]
    assert not market_data.is_enough(question)  # forecasts are searched for too


def test_the_price_is_the_last_line_of_a_direction_answer():
    head, tail = chats._trend_and_price([{"content": "BEL closing price on 2027-01-01: 404.75.\nRSI is 36."}])

    assert head == "**Trend (from the market data)**\n\nRSI is 36. [1]\n\n"
    assert tail.strip() == "BEL closing price on 2027-01-01: 404.75. [1]"


async def test_chart_points_for_a_day_and_the_year_so_far(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        return _reply({
            "get_intraday": [{"time": "2027-01-01 09:15", "close": 402.3, "high": 403.0, "low": 402.0},
                             {"time": "2027-01-01 09:20", "close": 402.0, "high": 402.4, "low": 401.6}],
            "get_price_history": [{"date": "2026-12-31", "close": 406.3}, {"date": "2027-01-01", "close": 404.75}],
        }[params["name"]])

    _server(monkeypatch, handler)
    market_data._CHART_CACHE.clear()
    day = await market_data.chart_points("BEL.NS", "1d")
    year = await market_data.chart_points("BEL.NS", "ytd")

    assert day["previous_close"] == 406.3 and day["points"][0]["at"] == "2027-01-01 09:15"
    assert [p["at"] for p in year["points"]] == ["2026-12-31", "2027-01-01"]
    assert year["previous_close"] == 406.3


async def test_a_chart_range_just_fetched_is_not_asked_for_again(monkeypatch):
    calls = []

    def handler(request):
        calls.append(1)
        return _reply([{"date": "2027-01-01", "close": 404.75}])

    _server(monkeypatch, handler)
    market_data._CHART_CACHE.clear()
    first = await market_data.chart_points("BEL.NS", "5d")
    asked = len(calls)

    assert await market_data.chart_points("BEL.NS", "5d") == first and len(calls) == asked
    market_data._CHART_CACHE.clear()


async def test_the_chart_needs_a_sign_in_and_a_sane_symbol(client, signed_in):
    assert (await client.get("/market/history", params={"symbol": "a b/c"})).status_code == 422
    client.cookies.clear()
    assert (await client.get("/market/history", params={"symbol": "BEL.NS"})).status_code == 401


async def test_comparing_two_stocks_says_which_has_no_data(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        if params["arguments"]["symbol"] == "LTI":
            return httpx.Response(200, text='event: message\ndata: {"jsonrpc":"2.0","id":1,"result":'
                                            '{"isError":true,"content":[{"type":"text","text":"No data"}]}}\n\n')
        return _reply({
            "get_quote": {"symbol": "INFY.NS", "name": "Infosys Limited", "date": "2027-01-01", "close": 1074.0},
            "get_recommendation": {"text": "HOLD: flat.", "note": "Not investment advice."},
        }[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What is INFY vs LTI ?")

    assert "1074.0" in source["content"] and "No market data for LTI (NSE)" in source["content"]
    assert market_data.is_enough("What is INFY vs LTI ?")


def test_every_supported_exchange_is_recognised_in_a_question():
    asked = market_data.asked_exchange
    assert asked("What is the share price of Infosys on NSE?") == "NSE"
    assert asked("What is the share price of Toyota in Tokyo?") == "TOKYO"
    assert asked("What is the share price of Tencent in Hong Kong?") == "HONGKONG"
    assert asked("What is the share price of Shell on LSE?") == "LSE"
    assert asked("What is the share price of Infosys on the US market?") == "US"
    assert asked("Infosys on NSE, now on BSE") == "BSE"       # the last one named
    # A company or place is not an exchange; the Indian ones count anywhere.
    assert asked("What is the share price of Singapore Airlines?") is None
    assert asked("Share price of Paris Hilton Corp") is None
    assert market_data._exchange("TCS price") == "NSE"


async def test_the_exchange_picked_in_the_chat_is_where_the_stocks_are_looked_up(monkeypatch):
    searched = []

    def handler(request):
        params = json.loads(request.content)["params"]
        arguments = params["arguments"]
        if params["name"] == "search_stocks":
            searched.append((arguments["query"], arguments["exchange"]))
            return _reply([{"symbol": "7203", "name": "Toyota Motor Corporation"}])
        searched.append((params["name"], arguments.get("exchange")))
        return _reply({
            "get_quote": {"symbol": "7203.T", "name": "Toyota Motor Corporation", "date": "2027-01-01", "close": 3000.0},
            "get_recommendation": {"text": "HOLD: flat.", "note": "Not investment advice."},
        }[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What is the share price of Toyota Motor in Tokyo?")

    assert "7203.T" in source["content"]
    assert ("Toyota Motor", "TOKYO") in searched and ("get_quote", "TOKYO") in searched
    # Two stocks, as the dropdown asks for them: each is searched on the chosen exchange.
    searched.clear()
    await market_data.lookup("What is the share price of Tata Consultancy Services vs Tech Mahindra on BSE?")
    assert {q for q, exchange in searched if exchange == "BSE"} >= {"Tata Consultancy Services", "Tech Mahindra"}
    assert not [e for q, e in searched if e == "NSE"]


async def test_a_company_not_listed_on_the_exchange_asked_for_is_said_so(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        assert params["name"] == "search_stocks" and params["arguments"]["exchange"] == "LSE"
        return _reply([])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What is the share price of Tata Consultancy Services on LSE?")

    assert source["title"] == "Market data: Tata Consultancy Services (not listed on LSE)"
    assert source["content"].startswith("No market data for Tata Consultancy Services on LSE")
    assert "exchange=LSE" in source["url"] and "/quote/" not in source["url"]   # no chart for it
    assert market_data.is_enough("What is the share price of Tata Consultancy Services on LSE?")
    # No exchange named: nothing said here, the web search may know the company.
    assert await market_data.lookup("What is the share price of Tata Consultancy Services?") == []


def test_the_exchange_is_read_however_it_is_typed():
    assert market_data._exchange("On bSE what was the change of TCS?") == "BSE"
    assert market_data._exchange("TCS on BSE") == "BSE" and market_data._exchange("TCS price") == "NSE"


def test_the_items_of_a_vs_question():
    items = market_data.compared_items
    assert items("TCS vs LTIM vs Techm") == ["TCS", "LTIM", "Techm"]
    assert items("What is INFY vs LTI ?") == ["INFY", "LTI"]
    assert items("On bSE what was the change of LTIM vs TCS vs techm?") == ["LTIM", "TCS", "techm"]
    assert items("How does Tata Motors vs Reliance stock price look today?") == ["Tata Motors", "Reliance"]
    assert items("Nifty versus Sensex") == ["Nifty", "Sensex"]
    assert items("Recommendation for TCS vs INFY?") == ["TCS", "INFY"]
    # Not stock questions, or nothing to say what is a name.
    assert items("Python vs Java") == [] and items("TCS VS INFY") == [] and items("TCS stock price") == []


async def test_a_compared_company_is_found_by_name(monkeypatch):
    queries = []

    def handler(request):
        params = json.loads(request.content)["params"]
        arguments = params["arguments"]
        if params["name"] == "search_stocks":
            queries.append(arguments["query"])
            return _reply([{"symbol": "TECHM", "name": "Tech Mahindra Limited"}] if arguments["query"] == "Techm" else [])
        if arguments["symbol"] == "LTIM":
            return httpx.Response(200, text='event: message\ndata: {"jsonrpc":"2.0","id":1,"result":'
                                            '{"isError":true,"content":[{"type":"text","text":"No data"}]}}\n\n')
        return _reply({
            "get_quote": {"symbol": f"{arguments.get('symbol')}.NS", "name": f"{arguments.get('symbol')} Limited",
                          "date": "2027-01-01", "close": 100.0},
            "get_recommendation": {"text": "HOLD: flat.", "note": "Not investment advice."},
        }[params["name"]])

    _server(monkeypatch, handler)
    sources = await market_data.lookup("TCS vs LTIM vs Techm")
    text = " ".join(source["content"] for source in sources)

    assert queries == ["Techm"]                      # tickers are not searched, the name is
    assert len(sources) == 2 and "TECHM" in text and "TCS" in text
    assert "No market data for LTIM (NSE)" in text
    assert "HOLD" not in text and "BUY" not in text  # a label per stock would read as advice
    assert market_data.is_enough("TCS vs LTIM vs Techm")


def test_a_follow_up_looks_back_to_the_last_question_that_names_a_stock():
    asked = ["What is BEL share price?", "TCS vs INFY price", "What are the recommendation for 3 of them?",
             "What are the recommendation for 3 of them?"]
    assert market_data.earlier_stock_question(asked) == "TCS vs INFY price"
    assert market_data.earlier_stock_question(["hello", "thanks"]) is None


async def test_a_recommendation_follow_up_keeps_the_signal_of_each_stock(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        symbol = params["arguments"].get("symbol")
        return _reply({
            "get_quote": {"symbol": f"{symbol}.NS", "name": f"{symbol} Limited", "date": "2027-01-01", "close": 100.0},
            "get_recommendation": {"text": "HOLD: flat.", "note": "Not investment advice."},
        }[params["name"]])

    _server(monkeypatch, handler)
    sources = await market_data.lookup("What are the recommendation for 3 of them?", "TCS vs INFY vs BEL price")
    text = " ".join(source["content"] for source in sources)

    assert len(sources) == 3 and text.count("HOLD: flat.") == 3   # asked for, so each keeps its signal
    [plain, *_] = await market_data.lookup("TCS vs INFY price")
    assert "HOLD" not in plain["content"]


async def test_a_loose_name_match_is_not_taken_for_the_company(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        if params["name"] == "search_stocks":
            return _reply([{"symbol": "MARUTI", "name": "Maruti Suzuki India Limited"}])
        return _reply({"get_quote": {"symbol": "INFY.NS", "name": "Infosys Limited", "date": "2027-01-01", "close": 1074.0},
                       "get_recommendation": {"text": "HOLD: flat.", "note": "Not investment advice."}}[params["name"]])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What is INFY vs Zomba stock price?")

    assert "1074.0" in source["content"] and "MARUTI" not in source["content"]
    assert "No market data for Zomba (NSE)" in source["content"]


def test_a_date_is_not_charted_as_a_price():
    answer = "- INFY: 2027-01-01 closing price: ₹1074\n- BEL: 2027-01-01 closing price: ₹404.75"

    assert [p["base"] for p in answer_chart.chart_data(answer)["points"]] == [1074, 404.75]
    assert all(p["low"] is None for p in answer_chart.chart_data(answer)["points"])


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


async def test_company_search_drops_pages_about_something_else(monkeypatch, web):
    queries = []

    async def searxng(params):
        queries.append(params["q"])
        return [{"url": f"https://example.com/{i}", "title": title, "content": "text"} for i, title in enumerate((
            "Bel Fuse, Inc. | Power solutions", "Beldex (BDX) price prediction",
            "Bharat Electronics share price target 2030", "BEL (NSE: BEL) forecast"))]

    async def no_pages(results):
        return results

    monkeypatch.setattr(web_search, "_searxng", searxng)
    monkeypatch.setattr(web_search, "with_pages", no_pages)
    results = await web.real_search("BEL over next 5 years?",
                                    companies=[("Bharat Electronics Limited", "BEL")])

    assert queries[0] == "Bharat Electronics share price target forecast"
    # Pages naming the company come first; the Bel Fuse and Beldex ones are gone either way.
    assert [r["title"] for r in results] == ["Bharat Electronics share price target 2030"]
    assert web_search._is_company({"title": "BEL (NSE: BEL) forecast"}, "Bharat Electronics Limited", "BEL")


@pytest.mark.parametrize("question, expected", [
    ("BSE Sensex Performance on 1st Oct", date(2026, 10, 1)),
    ("Nifty on October 1, 2025?", date(2025, 10, 1)),
    ("BEL share price on 2026-12-24", date(2026, 12, 24)),
    ("TCS share price on 30 Dec", date(2025, 12, 30)),
    ("Sensex yesterday", date(2026, 12, 27)),
    ("Sensex today", None),
    ("BEL over next 5 years?", None),
    ("Sensex on 31 June", None),
])
def test_asked_date(question, expected):
    assert market_data.asked_date(question, today=date(2026, 12, 28)) == expected


async def test_a_dated_question_gets_that_days_close(monkeypatch):
    def handler(request):
        tool = json.loads(request.content)["params"]["name"]
        assert tool in ("get_quote", "get_price_history")  # no signal: it is about today
        if tool == "get_quote":
            return _reply({"symbol": "^BSESN", "name": "S&P BSE SENSEX", "date": "2026-12-28", "close": 82531.79})
        return _reply([{"date": "2025-09-30", "close": 80000.0}, {"date": "2025-10-01", "close": 80800.0},
                       {"date": "2025-10-03", "close": 81000.0}])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("Sensex on 1 October 2025")
    assert source["content"] == ("S&P BSE SENSEX (^BSESN) closing price on 2025-10-01: 80800.0, "
                                 "up 800.00 (1.00%) from 80000.0 on 2025-09-30.")

    [holiday] = await market_data.lookup("Sensex on 2 October 2025")
    assert holiday["content"].startswith("There was no trading in S&P BSE SENSEX (^BSESN) on 2025-10-02. ")
    assert "82531" not in holiday["content"]


@pytest.mark.parametrize("question", ["Why BUY?", "why buy"])
def test_why_buy_is_about_the_previous_company(question):
    assert market_data.symbols(question) == []
    assert web_search.about_market(question, "BEL share price?")
    assert market_data.is_enough(question)


@pytest.mark.parametrize("question, period", [
    ("What is Bharat Electronics Limited's historical price trend?", ("1y", "year")),
    ("BEL price history over 5 years", ("5y", "five years")),
    ("Price trend of Infosys in the last month", ("1mo", "month")),
    ("BEL share price today", None),
    ("BEL price trend over next 5 years", None),
])
def test_history_period(question, period):
    assert market_data.history_period(question) == period


def test_company_name_with_an_apostrophe():
    assert market_data.company_name("What is Bharat Electronics Limited's historical price trend?") \
        == "Bharat Electronics Limited"


async def test_a_trend_question_gets_a_summary_not_every_row(monkeypatch):
    def handler(request):
        params = json.loads(request.content)["params"]
        if params["name"] == "search_stocks":
            return _reply([{"symbol": "BEL", "name": "Bharat Electronics Limited"}])
        if params["name"] == "get_quote":
            return _reply({"symbol": "BEL.NS", "name": "Bharat Electronics Limited", "date": "2026-12-28", "close": 120.0})
        assert params["name"] == "get_price_history" and params["arguments"]["period"] == "1y"
        return _reply([{"date": "2025-12-29", "close": 100.0}, {"date": "2026-03-02", "close": 90.0},
                       {"date": "2026-06-01", "close": 150.0}, {"date": "2026-12-28", "close": 120.0}])

    _server(monkeypatch, handler)
    [source] = await market_data.lookup("What is Bharat Electronics Limited's historical price trend?")

    assert source["content"] == (
        "Bharat Electronics Limited (BEL.NS) over the past year (2025-12-29 to 2026-12-28): up 20.0%, "
        "from 100.0 to 120.0.\nHighest close: 150.0 on 2026-06-01. Lowest close: 90.0 on 2026-03-02.\n\n"
        "- Dec 2025: ₹100.0\n- Mar 2026: ₹90.0\n- Jun 2026: ₹150.0\n- Dec 2026: ₹120.0")

    # The app draws these as a line graph.
    chart = answer_chart.chart_data(source["content"] + " [1]")
    assert [p["base"] for p in chart["points"]] == [100.0, 90.0, 150.0, 120.0] and chart["prefix"] == "₹"
    assert chart_figures.views(chart, "BEL price history")["selected"] == "line"


@pytest.mark.parametrize("question, expected", [
    ("Which stocks are recommended for BUY / HOLD/ SELL? Add a column of recommendation in the csv file", True),
    ("what shares should I sell today?", True),
    ("Suggest some stocks to buy", True),
    ("Which stocks does the report recommend to buy?", False),
    ("Should I buy BEL or TCS?", False),
    ("What is a stock split?", False),
])
def test_asks_for_picks(monkeypatch, question, expected):
    monkeypatch.setattr(market_data, "API_KEY", "test-key")
    assert market_data.asks_for_picks(question) is expected


@pytest.mark.parametrize("question, names", [
    # The misses of the 28 Dec tool-calling eval.
    ("how much is tcs trading at", ["tcs"]),
    ("What's Reliance Industries worth per share?", ["Reliance Industries"]),
    ("tata motors stock price", ["tata motors"]),
    ("BEL ka bhav kya hai?", ["BEL"]),
    ("Give me the latest quote for Asian Paints", ["Asian Paints"]),
    ("Explain what the Sensex is", []),
    # Not in the eval, so the new patterns aren't only fitted to it.
    ("how much is wipro trading at today?", ["wipro"]),
    ("hdfc bank share price", ["hdfc bank"]),
    ("infosys ka bhav", ["infosys"]),
    ("sone ka bhav kya hai?", []),
    ("What is the share price?", []),
    ("How much is a flight to Delhi?", []),
    ("Define a quote for a wedding card", []),
])
def test_names_in(monkeypatch, question, names):
    monkeypatch.setattr(market_data, "API_KEY", "test-key")
    assert market_data.names_in(question) == names


@pytest.mark.parametrize("question, code", [
    ("What is the US dollar to Indian rupee exchange rate today?", "USD"),
    ("USD/INR", "USD"),
    ("euro in rupees", "EUR"),
    ("Why did the dollar to rupee rate change?", None),
    ("What was USD to INR on 1st October?", None),
    ("What is the price of gold in rupees?", None),
])
def test_currency(question, code):
    assert market_data.currency(question) == code


async def test_an_exchange_rate_comes_from_market_data(monkeypatch):
    def handler(request):
        assert "USDINR=X" in request.content.decode()
        return _reply({"symbol": "USDINR=X", "date": "2026-12-28", "close": 93.48})

    _server(monkeypatch, handler)
    (rate,) = await market_data.lookup("What is the US dollar to Indian rupee exchange rate today?")
    assert rate["content"].startswith("Exchange rate on 2026-12-28: 1 USD = ₹93.48")


def test_company_name_with_only_an_apostrophe():
    assert market_data.company_name("What is Bharat Electronics' price trend over 1 year?") == "Bharat Electronics"


@pytest.mark.parametrize("question, model_asked", [
    ("BEL share price?", False),
    ("What is the BEL share price in my portfolio file?", True),
])
async def test_documents_in_the_chat_dont_send_a_price_question_to_the_model(
        client, signed_in, chain, vector_store, web, monkeypatch, question, model_asked):
    async def lookup(question, previous=None):
        return [SOURCE]

    monkeypatch.setattr(market_data, "lookup", lookup)
    vector_store.results = [Document(page_content="Sensex closed below 22,900.")]
    chat_id = (await client.post("/chats", json={})).json()["id"]

    response = await client.post(f"/chats/{chat_id}/messages", json={"content": question})

    assert bool(chain.calls) == model_asked
    if not model_asked:
        assert response.json()["content"] == f"{SOURCE['content']} [1]"
