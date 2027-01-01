"""Stock and index figures for chat answers, from the market-data MCP service (ROADMAP step 5).

The backend picks the tool itself instead of leaving it to the small chat model: a price question
naming a ticker, an index or a company gets the quote and signal (and, for a question about the
years ahead, five years of closes) as numbered sources, like web results. Off while
MARKET_DATA_API_KEY is empty. Any failure means no market data, and the chat goes on to web search."""

import asyncio
import json
import logging
import os
import re
from urllib.parse import quote_plus
from time import monotonic
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import web_search

log = logging.getLogger(__name__)

URL = os.environ.get("MARKET_DATA_URL", "http://market-data:8000/mcp")
API_KEY = os.environ.get("MARKET_DATA_API_KEY", "")
TIMEOUT = 20
MAX_SYMBOLS = 3

_INTENT = re.compile(
    r"\b(share price|stock price|closing price|price of|quote|shares?|stock|buy|sell|hold|invest|recommend\w*|outlook|forecast|"
    r"predict(ion)?|target|perform(ance|ing)?|trading at|worth per share|ka bhaa?v|next (few |\d+ )?years?|sensex|nifty|"
    r"(?:today|day|intraday)(?:['’]s)? (?:high|low)|(?:high|low) today)\b",
    re.IGNORECASE)
# "Explain what the Sensex is" wants an explanation, not its level.
_DEFINITION = re.compile(r"\s*(explain|define)\b", re.IGNORECASE)
_NEEDS_WEB = re.compile(r"\b(why|news|announce\w*|results?|order book|reason)\b", re.IGNORECASE)
_INDEX = re.compile(r"\b(bank ?nifty|nifty(?: ?50)?|sensex|nasdaq|s&p ?500|dow)\b", re.IGNORECASE)
_INDEX_SYMBOLS = {"banknifty": "BANKNIFTY", "nifty": "NIFTY", "nifty50": "NIFTY", "sensex": "SENSEX",
                  "nasdaq": "NASDAQ", "s&p500": "SP500", "dow": "DOW"}
_NOT_TICKERS = web_search._NOT_TICKERS | {"BSE", "NSE", "US", "USA", "UK", "USD", "INR", "RS", "IPO", "ETF",
                                          "RSI", "PE", "EPS", "CEO", "NYSE", "SIP", "FD", "IT", "I", "LSE"}
# "Infosys share price", "share price of Tata Motors": the company is looked up by name.
_NAMED = (re.compile(r"\b(?:share|stock) price of ([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,3})"),
          re.compile(r"\b([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,3}) (?:share|stock)s?\b"),
          # "Bharat Electronics Limited's historical price", "Reliance Industries' price", "price history of Infosys"
          re.compile(r"\b([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,4})(?:['’]s|(?<=s)['’]) (?:historical |share |stock )*price"),
          re.compile(r"\b(?:price (?:trend|history|movement|performance|chart|graph)|historical (?:share |stock )?price)"
                     r" (?:of|for) ([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,4})"))
# Forms that say where the name is, so it needn't be capitalised ("tata motors stock price").
_WORDS = r"([\w&.'’-]+(?: [\w&.'’-]+){0,3}?)"
_PHRASED = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"\bhow much is {_WORDS} trading at\b",
    rf"\b{_WORDS} worth per share\b",
    rf"\bquote (?:for|of) {_WORDS}(?: today| now)?[?.!]*$",
    rf"\b{_WORDS} ka (?:share )?bhaa?v\b",
    rf"^\s*{_WORDS} (?:stock|share) price\b"))
_QUESTION_WORDS = {"what's", "what’s", "of", "me", "my", "it", "its", "this", "that", "live", "today", "gold",
                   "silver", "sona", "sone", "chandi", "which", "suggest", "recommend", "best", "top", "some", "what", "how", "is", "are", "should", "can", "will", "show", "tell", "give", "the", "a",
                   "do", "does", "today's", "current", "latest", "buy", "sell"}


# "Price trend" and "price history" ask how it moved, not what it is now.
_HISTORY = re.compile(r"\b(?:price (?:trend|history|movement|performance|chart|graph)|historical (?:share |stock )?price"
                      r"|(?:share|stock) (?:trend|history|performance))", re.IGNORECASE)
_PERIODS = ((r"\b(?:5|five) ?years?\b", "5y", "five years"), (r"\b(?:6|six) ?months?\b", "6mo", "six months"),
            (r"\b(?:3|three) ?months?\b|\bquarter\b", "3mo", "three months"),
            (r"\b(?:1 |one |last |past )month\b", "1mo", "month"), (r"\bweek\b", "5d", "five trading days"))


def history_period(question: str) -> tuple[str, str] | None:
    """(period, in words) for a question about how a price moved, else None. A year unless it says."""
    if not _HISTORY.search(question) or web_search.is_outlook(question):
        return None
    return next(((period, words) for pattern, period, words in _PERIODS
                 if re.search(pattern, question, re.IGNORECASE)), ("1y", "year"))


# The exchanges market-data serves. "US" stands for NYSE and Nasdaq together, as the server takes it.
# The Indian ones count wherever they appear; the others only after a word like "on" or "in", since
# "Singapore Airlines" or "Paris" may be a company or a place.
_EXCHANGE = re.compile(
    r"\b(?P<us>nasdaq listed|on nasdaq|nyse|us stock|us market)\b"
    r"|\b(?P<india>nse|bse)\b"
    r"|\b(?:on|in|at|from|listed on) (?:the )?(?P<other>lse|tokyo|hong ?kong|shanghai|shenzhen|toronto|australia|xetra|paris|singapore)\b",
    re.IGNORECASE)


def asked_exchange(text: str) -> str | None:
    """The exchange a question names ("on BSE", "in Tokyo"; the last one if several), else None."""
    found = list(_EXCHANGE.finditer(text))
    if not found:
        return None
    last = found[-1]
    return "US" if last["us"] else (last["india"] or last["other"]).upper().replace(" ", "")


def _exchange(text: str) -> str:
    return asked_exchange(text) or "NSE"


_EXCHANGE_LABELS = {"US": "the US market", "NSE": "NSE", "BSE": "BSE", "LSE": "LSE", "XETRA": "Xetra",
                    "HONGKONG": "Hong Kong"}


def _not_listed(names: list[str], exchange: str) -> dict:
    """Said outright when the exchange was asked for by name and the company has nothing there: the
    answer is this note, not web pages about something else. The URL carries the exchange, so that
    the chat's exchange dropdown still shows where we looked."""
    where = _EXCHANGE_LABELS.get(exchange, exchange.title())
    who = ", ".join(names)
    return {"title": f"Market data: {who} (not listed on {where})",
            "url": f"https://finance.yahoo.com/lookup?s={quote_plus(who)}&exchange={exchange}",
            "content": f"No market data for {who} on {where}: it may not be listed there, or under another name. "
                       "Try another exchange.",
            "company": None}


def price_label(day: str, exchange: str, now: datetime | None = None) -> str:
    """"closing price" only once that day's trading is over: during it, a quote is just the latest
    price. Closing times allow for delayed data; US time ignores summer time, so it errs by an hour
    towards "latest price"."""
    hours, closes = (-5, time(16, 15)) if exchange == "US" else (5.5, time(15, 45))
    local = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=hours)))
    return "latest price" if day == local.date().isoformat() and local.time() < closes else "closing price"


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (r"(?P<m>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
          r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?")
_DAY = r"(?P<d>\d{1,2})(?:st|nd|rd|th)?\b"
_YEAR = r"(?:,? (?P<y>20\d\d))?"
_DATES = (re.compile(r"\b(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)\b"),
          re.compile(rf"\b{_DAY}(?: of)? {_MONTH}{_YEAR}", re.IGNORECASE),
          re.compile(rf"\b{_MONTH} {_DAY}{_YEAR}", re.IGNORECASE))


def asked_date(question: str, today: date | None = None) -> date | None:
    """The past day a question is about ("on 1st Oct", "yesterday"), else None. Without a year it
    is the latest such day."""
    today = today or datetime.now(timezone(timedelta(hours=5.5))).date()
    if re.search(r"\byesterday\b", question, re.IGNORECASE):
        return today - timedelta(days=1)
    for pattern in _DATES:
        if found := pattern.search(question):
            month = found["m"]
            month = int(month) if month.isdigit() else _MONTHS.index(month[:3].lower()) + 1
            try:
                day = date(int(found["y"] or today.year), month, int(found["d"]))
                if not found["y"] and day > today:
                    day = day.replace(year=day.year - 1)
            except ValueError:  # "31 June"
                return None
            return day if day < today else None
    return None


def symbols(question: str) -> list[str]:
    """Indices and capital tickers named in the question."""
    found = [_INDEX_SYMBOLS[m.lower().replace(" ", "")] for m in _INDEX.findall(question)]
    # Text typed all in capitals says nothing about tickers.
    if question != question.upper():
        rest = _INDEX.sub(" ", question)
        found += [w for w in re.findall(r"\b[A-Z]{2,10}\b", rest) if w not in _NOT_TICKERS]
    return list(dict.fromkeys(found))[:MAX_SYMBOLS]


_VS = re.compile(r"\bvs\b\.?|\bversus\b", re.IGNORECASE)
_AROUND_ITEM = _QUESTION_WORDS | {"compare", "and", "or", "stock", "stocks", "share", "shares", "price", "prices",
                                  "performance", "chart", "graph", "closing", "now", "change", "changes", "changed", "move", "moved", "for", "about",
                                  "recommendation", "recommendations", "recommend", "recommended", "rating", "signal", "signals", "on", "in"}
_RECOMMENDATION = re.compile(r"\b(recommend\w*|rating|signals?)\b", re.IGNORECASE)


def _as_symbol(item: str) -> str | None:
    """An index or a capital ticker written as it is ("Nifty", "TCS"), else None."""
    if index := _INDEX_SYMBOLS.get(re.sub(r"\s", "", item).lower()):
        return index
    return item if re.fullmatch(r"[A-Z]{2,10}", item) and item not in _NOT_TICKERS else None


def compared_items(question: str) -> list[str]:
    """The items of "A vs B vs C" in order, each a ticker, an index or a company name ("Techm").
    [] unless it reads as a stock question: all in capitals says nothing about names, and
    "Python vs Java" has neither a ticker nor a price word."""
    parts = _VS.split(question)
    if len(parts) < 2 or question == question.upper():
        return []
    items = []
    for number, part in enumerate(parts):
        words = re.findall(r"[\w&.'’-]+", part)
        # Around "vs" sits the item; the rest of the part is the question ("What is", "price today").
        words = words[-4:] if number == 0 else words[:4]
        while words and words[0].lower() in _AROUND_ITEM:
            words.pop(0)
        if number:  # what follows the item starts at the first such word: "Reliance stock price look today"
            words = next(([w for w in words[:at]] for at, w in enumerate(words) if at and w.lower() in _AROUND_ITEM), words)
        while words and words[-1].lower().rstrip(".") in _AROUND_ITEM:
            words.pop()
        if words:
            items.append(" ".join(words).rstrip("."))
    items = list(dict.fromkeys(items))[:MAX_SYMBOLS]
    if len(items) < 2 or not (_INTENT.search(question) or any(_as_symbol(item) for item in items)):
        return []
    return items


def earlier_stock_question(questions: list[str]) -> str | None:
    """The latest of the chat's earlier questions that names a stock, for a follow-up ("what are the
    recommendations for 3 of them?"). Not simply the last question: asked twice, or after a remark
    with no stock in it, that one names nothing."""
    return next((q for q in reversed(questions) if symbols(q) or company_name(q) or compared_items(q)), None)


async def _resolve(mcp, item: str, exchange: str) -> str | None:
    """The symbol of one compared item: an index or ticker as written, else the listing whose name
    starts like it ("Techm" is Tech Mahindra). None when nothing close is listed, so that a loose
    search match is never taken for the company asked about."""
    if symbol := _as_symbol(item):
        return symbol
    try:
        matches = await _call(mcp, "search_stocks", query=item, exchange=exchange)
    except Exception as exc:
        log.warning("Market data search for %r failed: %s", item, exc)
        return None
    key = re.sub(r"[^a-z0-9]", "", item.lower())
    for match in [matches] if isinstance(matches, dict) else matches or []:
        name = f"{match.get('name', '')} {match.get('symbol', '')}".lower()
        if key and (re.sub(r"[^a-z0-9]", "", name).startswith(key)
                    or all(any(w.startswith(part) for w in re.findall(r"[a-z0-9]+", name))
                           for part in re.findall(r"[a-z0-9]+", item.lower()))):
            return match["symbol"]
    return None


def company_name(question: str) -> str | None:
    for pattern in _NAMED + _PHRASED:
        for match in pattern.finditer(question):
            words = match.group(1).split()
            while words and words[0].lower() in _QUESTION_WORDS:
                words.pop(0)
            if words:
                return " ".join(words).rstrip(".")
    return None


@asynccontextmanager
async def session():
    """An MCP session with the market-data server, for any number of tool calls (the server limits
    requests per minute, so don't open one per call). An HTTP error ends the session: the call sees
    a cancellation and the error itself is raised here, on the way out."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, headers={"Authorization": f"Bearer {API_KEY}"}) as http, \
                streamable_http_client(URL, http_client=http) as (read, write, _), \
                ClientSession(read, write, read_timeout_seconds=timedelta(seconds=TIMEOUT)) as mcp:
            await mcp.initialize()
            yield mcp
    except BaseExceptionGroup as group:  # the SDK's task groups wrap every error
        error = group
        while isinstance(error, BaseExceptionGroup):
            error = error.exceptions[0]
        raise error from group


async def _call(mcp: ClientSession, tool: str, **arguments):
    """One tool call. Raises on any error."""
    result = await mcp.call_tool(tool, arguments)
    if result.isError:
        raise ValueError(result.content[0].text)
    structured = result.structuredContent
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured or json.loads(result.content[0].text)


# "Today's high", "the low on 30 Dec": that day's range, not a 52-week or 50-day one.
_DAY_RANGE = re.compile(r"\b(high|low)\b", re.IGNORECASE)
_LONG_RANGE = re.compile(r"\b(week|month|year|all[- ]time|\d+[- ]?(?:day|dma))", re.IGNORECASE)


def asks_day_range(question: str) -> bool:
    return bool(_DAY_RANGE.search(question)) and not _LONG_RANGE.search(question)


def _range_line(title: str, point: dict) -> str | None:
    if "high" not in point or "low" not in point:
        return None
    return f"{title} on {point['date']}: day's high {point['high']}, day's low {point['low']}."


async def _on_date(mcp: ClientSession, quote: dict, symbol: str, exchange: str, day: date,
                   day_range: bool = False) -> dict | None:
    """That day's close and its change, from the price history; None when it isn't covered."""
    try:
        history = await _call(mcp, "get_price_history", symbol=symbol, period="5y", exchange=exchange)
    except Exception as exc:
        log.warning("Market data history for %s failed: %s", symbol, exc)
        return None
    before = [point for point in history if point["date"] <= day.isoformat()]
    if len(before) < 2:
        return None
    last, point = before[-2], before[-1]
    name = quote.get("name") or quote["symbol"]
    title = f"{name} ({quote['symbol']})"
    change = point["close"] - last["close"]
    line = (f"{title} closing price on {point['date']}: {point['close']}, "
            f"{'up' if change >= 0 else 'down'} {abs(change):.2f} ({abs(change) / last['close']:.2%}) "
            f"from {last['close']} on {last['date']}.")
    if day_range and (extra := _range_line(title, point)):
        line = f"{extra}\n{line}"
    if point["date"] != day.isoformat():
        line = f"There was no trading in {title} on {day.isoformat()}. " + line
    return {"title": f"Market data: {title}", "url": f"https://finance.yahoo.com/quote/{quote['symbol']}/history",
            "content": line, "published": point["date"], "company": None}


def _graph_points(history: list[dict], exchange: str) -> str:
    """Up to 12 closes as "- Mar 2026: ₹412.95" lines, which the app draws as a graph
    (answer_chart.py): each month's last close, or evenly spaced days for a short period."""
    def day(point):
        return date.fromisoformat(point["date"])

    months = {point["date"][:7]: point for point in history}
    if len(months) > 3:
        step = max(1, len(months) // 12)
        chosen = list(months.values())[::-step][:12][::-1]
        label = "%b %Y"
    else:
        step = max(1, -(-len(history) // 12))
        chosen = history[::-step][::-1]
        label = "%b %d"
    sign = "₹" if exchange in ("NSE", "BSE") else ""
    return "\n".join(f"- {day(p).strftime(label)}: {sign}{p['close']}" for p in chosen)


async def _movement(mcp: ClientSession, quote: dict, symbol: str, exchange: str,
                    period: tuple[str, str]) -> dict | None:
    """A few lines on how the price moved, rather than every day's row."""
    try:
        history = await _call(mcp, "get_price_history", symbol=symbol, period=period[0], exchange=exchange)
    except Exception as exc:
        log.warning("Market data history for %s failed: %s", symbol, exc)
        return None
    if len(history) < 2:
        return None
    first, last = history[0], history[-1]
    high, low = max(history, key=lambda p: p["close"]), min(history, key=lambda p: p["close"])
    title = f"{quote.get('name') or quote['symbol']} ({quote['symbol']})"
    change = (last["close"] - first["close"]) / first["close"]
    content = (f"{title} over the past {period[1]} ({first['date']} to {last['date']}): "
               f"{'up' if change >= 0 else 'down'} {abs(change):.1%}, from {first['close']} to {last['close']}.\n"
               f"Highest close: {high['close']} on {high['date']}. Lowest close: {low['close']} on {low['date']}.\n\n"
               f"{_graph_points(history, exchange)}")
    return {"title": f"Market data: {title}", "url": f"https://finance.yahoo.com/quote/{quote['symbol']}/history",
            "content": content, "published": last["date"], "company": None}


async def _source(mcp: ClientSession, symbol: str, exchange: str, outlook: bool,
                  day: date | None = None, period: tuple[str, str] | None = None,
                  day_range: bool = False,
                  direction: bool = False) -> dict | None:
    try:
        quote = await _call(mcp, "get_quote", symbol=symbol, exchange=exchange)
    except Exception as exc:
        log.warning("Market data for %s (%s) failed: %s", symbol, exchange, exc)
        return None
    if day:  # today's price and signal would answer a different question
        return await _on_date(mcp, quote, symbol, exchange, day, day_range)
    if period:
        return await _movement(mcp, quote, symbol, exchange, period)
    name = quote.get("name") or quote["symbol"]
    lines = [f"{name} ({quote['symbol']}) {price_label(quote['date'], exchange)} on {quote['date']}: {quote['close']}."]
    if day_range:
        try:
            history = await _call(mcp, "get_price_history", symbol=symbol, period="5d", exchange=exchange)
            point = next((p for p in history if p["date"] == quote["date"]), None)
            if point and (extra := _range_line(f"{name} ({quote['symbol']})", point)):
                lines.insert(0, extra)
        except Exception as exc:  # the price alone is still worth having
            log.warning("Market data range for %s failed: %s", symbol, exc)
    try:
        signal = await _call(mcp, "get_recommendation", symbol=symbol, exchange=exchange)
        if direction:  # a BUY label would read as "yes, it will rise": keep the observations without it
            lines.append(re.sub(r"\b(?:BUY|HOLD|SELL):\s*", "", signal["text"]))
        else:
            lines.append(f"{signal['text']} {signal['note']}")
        if outlook:
            history = await _call(mcp, "get_price_history", symbol=symbol, period="5y", exchange=exchange)
            years = {point["date"][:4]: point for point in history}  # each year's last close
            lines.append("Past closing prices (history, not a forecast): "
                         + ", ".join(f"{p['date']}: {p['close']}" for p in years.values()) + ".")
    except Exception as exc:  # the price alone is still worth having
        log.warning("Market data details for %s failed: %s", symbol, exc)
    return {"title": f"Market data: {name} ({quote['symbol']})",
            "url": f"https://finance.yahoo.com/quote/{quote['symbol']}",
            "content": "\n".join(lines), "published": quote["date"],
            # For the web search: an index has no company name to search for.
            "company": None if quote["symbol"].startswith("^") or not quote.get("name")
            else (quote["name"], quote["symbol"].split(".")[0])}


# The chart's time ranges → get_price_history's period ("1d" is intraday, "ytd" is cut from a year).
CHART_RANGES = {"1d": None, "5d": "5d", "1mo": "1mo", "3mo": "3mo", "6mo": "6mo", "ytd": "1y", "1y": "1y", "5y": "5y"}
_SUFFIX_EXCHANGES = {".NS": "NSE", ".BO": "BSE"}


# The server limits requests per minute, shared with the chat's price answers, and each range
# clicked costs several: a range just fetched is answered from here.
_CHART_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_CHART_TTL = 60


async def chart_points(symbol: str, span: str) -> dict:
    now = monotonic()
    for key in [k for k, (at, _) in _CHART_CACHE.items() if now - at >= _CHART_TTL]:
        del _CHART_CACHE[key]
    if (symbol, span) not in _CHART_CACHE:
        _CHART_CACHE[symbol, span] = (now, await _chart_points(symbol, span))
    return _CHART_CACHE[symbol, span][1]


async def _chart_points(symbol: str, span: str) -> dict:
    """{"points": [{"at", "close", "high", "low"}], "previous_close"} for a quote symbol such as
    BEL.NS, as market data sources link it. Raises when the server can't give it."""
    exchange = _SUFFIX_EXCHANGES.get(symbol[-3:].upper(), "NYSE")
    previous = None
    async with session() as mcp:
        if span == "1d":
            rows = _as_list(await _call(mcp, "get_intraday", symbol=symbol, exchange=exchange))
            daily = _as_list(await _call(mcp, "get_price_history", symbol=symbol, period="5d", exchange=exchange))
            if rows:
                previous = next((p["close"] for p in reversed(daily) if p["date"] < rows[-1]["time"][:10]), None)
        else:
            rows = _as_list(await _call(mcp, "get_price_history", symbol=symbol, period=CHART_RANGES[span],
                                        exchange=exchange))
            if span == "ytd" and rows:
                # Measured from last year's final close, which starts the line: on 1 January
                # there is only one day of this year to draw.
                year = rows[-1]["date"][:4]
                before = [p for p in rows if p["date"][:4] < year]
                if before:
                    previous = before[-1]["close"]
                rows = before[-1:] + [p for p in rows if p["date"][:4] == year]
    return {"points": [{"at": p.get("time") or p["date"], "close": p["close"],
                        "high": p.get("high"), "low": p.get("low")} for p in rows],
            "previous_close": previous}


def _as_list(value) -> list:
    # A one-item list arrives as the item itself from some MCP versions.
    return [value] if isinstance(value, dict) else value


def names_in(question: str) -> list[str]:
    """The tickers or company the rules would look up for a question on its own (evals/run_tools.py)."""
    if _DEFINITION.match(question) or not _INTENT.search(question) or asks_for_picks(question):
        return []
    name = company_name(question)
    return symbols(question) or ([name] if name else [])


# "US dollar to Indian rupee exchange rate": the model copied converter pages and left the rate out.
_CURRENCIES = {"USD": r"usd|us dollars?|dollars?", "EUR": r"eur|euros?", "GBP": r"gbp|pounds?(?: sterling)?",
               "AED": r"aed|dirhams?"}
_RUPEE = r"(?:inr|(?:indian )?rupees?)"
_FX = {code: re.compile(rf"\b(?:{words})\b ?(?:to|in|vs\.?|versus|against|/|-) ?(?:the )?{_RUPEE}\b", re.IGNORECASE)
       for code, words in _CURRENCIES.items()}


def currency(question: str) -> str | None:
    """The currency whose rupee rate is asked for now, else None. A past day, a trend, a reason or a
    forecast goes on to web search."""
    if _DEFINITION.match(question) or _NEEDS_WEB.search(question) or web_search.is_outlook(question) \
            or asked_date(question) or _HISTORY.search(question):
        return None
    return next((code for code, pattern in _FX.items() if pattern.search(question)), None)


async def _exchange_rate(mcp: ClientSession, code: str) -> dict | None:
    symbol = f"{code}INR=X"
    try:
        # Currency symbols take no exchange suffix, as US ones don't.
        quote = await _call(mcp, "get_quote", symbol=symbol, exchange="NYSE")
    except Exception as exc:
        log.warning("Market data for %s failed: %s", symbol, exc)
        return None
    return {"title": f"Market data: {code}/INR", "url": f"https://finance.yahoo.com/quote/{symbol}",
            "content": f"Exchange rate on {quote['date']}: 1 {code} = ₹{quote['close']} (may be delayed).",
            "published": quote["date"], "company": None}


# "INFY vs TCS", "compare BEL and HAL": their prices, without the words "share price".
_COMPARE = re.compile(r"\bvs\b\.?|\bversus\b|\bcompare\b", re.IGNORECASE)


def compares_stocks(question: str) -> bool:
    return bool(_COMPARE.search(question)) and (len(symbols(question)) >= 2 or len(compared_items(question)) >= 2)


async def lookup(question: str, previous: str | None = None) -> list[dict]:
    """Sources for a price question, else []. A follow-up ("should I buy it?") uses the previous
    question's company."""
    if API_KEY and (code := currency(question)):
        try:
            async with session() as mcp:
                rate = await _exchange_rate(mcp, code)
        except Exception as exc:
            log.warning("Market data lookup failed: %s", exc)
            return []
        return [rate] if rate else []
    if not API_KEY or _DEFINITION.match(question) \
            or not (_INTENT.search(question) or _HISTORY.search(question) or compares_stocks(question)):
        return []
    subject = question
    if not symbols(question) and not company_name(question) and previous \
            and re.search(r"\b(?i:it|its|they|their|them|that company)\b|\b(BUY|HOLD|SELL)\b|^(?i:why (buy|hold|sell))\b",
                          question):
        subject = previous
    names, company = symbols(subject), company_name(subject)
    # A follow-up ("the same on BSE") names its own exchange; otherwise the earlier question's.
    exchange = asked_exchange(question) or _exchange(subject)
    items = compared_items(subject)
    if not names and not company and not items:
        return []
    try:
        async with session() as mcp:
            unknown: list[str] = []
            if items:
                resolved = await asyncio.gather(*(_resolve(mcp, item, exchange) for item in items))
                unknown = [item for item, symbol in zip(items, resolved) if not symbol]
                names = list(dict.fromkeys(symbol for symbol in resolved if symbol))
            elif not names:
                matches = await _call(mcp, "search_stocks", query=company, exchange=exchange)
                # A one-item list arrives as the item itself from some MCP versions.
                matches = [matches] if isinstance(matches, dict) else matches
                names = [matches[0]["symbol"]] if matches else []
                unknown = [] if matches else [company]
            outlook = web_search.is_outlook(question)
            found = await asyncio.gather(*(_source(mcp, s, exchange, outlook, asked_date(question), history_period(question),
                                                   asks_day_range(question),
                                                   web_search.asks_direction(question)
                                                   or (len(items) > 1 and not _RECOMMENDATION.search(question)))
                                           for s in names))
            # Said outright: asked to compare, the model made figures up for the missing one.
            missing = unknown + [s for s, source in zip(names, found) if not source]
            if missing and (priced := [source for source in found if source]):
                priced[-1]["content"] += (f"\nNo market data for {', '.join(missing)} ({exchange}): the symbol "
                                          "may be wrong, renamed or no longer listed.")
    except Exception as exc:
        log.warning("Market data lookup failed: %s", exc)
        return []
    if not any(found):
        absent = unknown + [s for s in names if s not in unknown]
        if absent and asked_exchange(question):
            return [_not_listed(absent, exchange)]
    return [source for source in found if source]


# "Which stocks are recommended for BUY?", "what shares should I sell?": asks us to pick stocks.
_PICKS = re.compile(r"\b(which|what|best|top|suggest|recommend)\b[^.?!]{0,30}\b(stocks?|shares)\b"
                    r"[^.?!]{0,40}\b(buy|hold|sell|recommended|invest)\b", re.IGNORECASE)
NO_PICKS_REPLY = ("I don't pick stocks: a list put together from news pages can be wrong, especially what to sell. "
                  "Name up to 3 stocks (for example \"Should I buy BEL or TCS?\"), or upload a CSV under "
                  "Management → Documents → Stock recommendations to get BUY / HOLD / SELL for each one. "
                  "Those signals are rule-based on past prices, not investment advice.")


def asks_for_picks(question: str) -> bool:
    """Whether the question wants stocks chosen for it, with none named and no document referred to."""
    return bool(API_KEY and _PICKS.search(question)) and not symbols(question) and not company_name(question) \
        and not re.search(r"\b(document|report|pdf|attach\w*|article)\b|\b(in|from) (the|this|my) file\b", question, re.IGNORECASE)


_ABOUT_DOCUMENT = re.compile(r"\b(documents?|reports?|pdf|csv|sheet|portfolio|files?|attach\w*|upload\w*|article)\b",
                             re.IGNORECASE)


def about_document(question: str) -> bool:
    """Whether the question refers to something the user added, so its text is needed too."""
    return bool(_ABOUT_DOCUMENT.search(question))


def is_enough(question: str) -> bool:
    """Whether market data answers the question without web pages: not for forecasts or news.
    "Why BUY?" asks about this service's own signal, so a broker's view would not explain it."""
    if re.match(r"\s*why (buy|hold|sell)\b", question, re.IGNORECASE):
        return True
    return not web_search.is_outlook(question) and not _NEEDS_WEB.search(question) \
        and not re.search(r"\b(predict|prediction|target)\b", question, re.IGNORECASE)
