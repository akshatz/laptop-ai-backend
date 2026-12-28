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
from datetime import datetime, time, timedelta, timezone

import httpx

import web_search

log = logging.getLogger(__name__)

URL = os.environ.get("MARKET_DATA_URL", "http://market-data:8000/mcp")
API_KEY = os.environ.get("MARKET_DATA_API_KEY", "")
TIMEOUT = 20
MAX_SYMBOLS = 3

_INTENT = re.compile(
    r"\b(share price|stock price|price of|quote|shares?|stock|buy|sell|hold|invest|outlook|forecast|"
    r"predict(ion)?|target|perform(ance|ing)?|trading at|next (few |\d+ )?years?|sensex|nifty)\b",
    re.IGNORECASE)
_NEEDS_WEB = re.compile(r"\b(why|news|announce\w*|results?|order book|reason)\b", re.IGNORECASE)
_INDEX = re.compile(r"\b(bank ?nifty|nifty(?: ?50)?|sensex|nasdaq|s&p ?500|dow)\b", re.IGNORECASE)
_INDEX_SYMBOLS = {"banknifty": "BANKNIFTY", "nifty": "NIFTY", "nifty50": "NIFTY", "sensex": "SENSEX",
                  "nasdaq": "NASDAQ", "s&p500": "SP500", "dow": "DOW"}
_NOT_TICKERS = web_search._NOT_TICKERS | {"BSE", "NSE", "US", "USA", "UK", "USD", "INR", "RS", "IPO", "ETF",
                                          "RSI", "PE", "EPS", "CEO", "NYSE", "SIP", "FD", "IT", "I"}
# "Infosys share price", "share price of Tata Motors": the company is looked up by name.
_NAMED = (re.compile(r"\b(?:share|stock) price of ([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,3})"),
          re.compile(r"\b([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,3}) (?:share|stock)s?\b"))
_QUESTION_WORDS = {"what", "how", "is", "are", "should", "can", "will", "show", "tell", "give", "the", "a",
                   "do", "does", "today's", "current", "latest", "buy", "sell"}


def _exchange(text: str) -> str:
    if re.search(r"\b(nasdaq listed|on nasdaq|nyse|us stock|us market)\b", text, re.IGNORECASE):
        return "US"
    return "BSE" if re.search(r"\bBSE\b", text) else "NSE"


def price_label(day: str, exchange: str, now: datetime | None = None) -> str:
    """"closing price" only once that day's trading is over: during it, a quote is just the latest
    price. Closing times allow for delayed data; US time ignores summer time, so it errs by an hour
    towards "latest price"."""
    hours, closes = (-5, time(16, 15)) if exchange == "US" else (5.5, time(15, 45))
    local = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=hours)))
    return "latest price" if day == local.date().isoformat() and local.time() < closes else "closing price"


def symbols(question: str) -> list[str]:
    """Indices and capital tickers named in the question."""
    found = [_INDEX_SYMBOLS[m.lower().replace(" ", "")] for m in _INDEX.findall(question)]
    # Text typed all in capitals says nothing about tickers.
    if question != question.upper():
        rest = _INDEX.sub(" ", question)
        found += [w for w in re.findall(r"\b[A-Z]{2,10}\b", rest) if w not in _NOT_TICKERS]
    return list(dict.fromkeys(found))[:MAX_SYMBOLS]


def company_name(question: str) -> str | None:
    for pattern in _NAMED:
        for match in pattern.finditer(question):
            words = match.group(1).split()
            while words and words[0].lower() in _QUESTION_WORDS:
                words.pop(0)
            if words:
                return " ".join(words).rstrip(".")
    return None


async def _call(client: httpx.AsyncClient, tool: str, **arguments):
    """One MCP tools/call (the server is stateless, so no session is needed). Raises on any error."""
    response = await client.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": tool, "arguments": arguments}})
    response.raise_for_status()
    data = next(line[5:] for line in response.text.splitlines() if line.startswith("data:"))
    result = json.loads(data)["result"]
    if result.get("isError"):
        raise ValueError(result["content"][0]["text"])
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured or json.loads(result["content"][0]["text"])


async def _source(client: httpx.AsyncClient, symbol: str, exchange: str, outlook: bool) -> dict | None:
    try:
        quote = await _call(client, "get_quote", symbol=symbol, exchange=exchange)
    except Exception as exc:
        log.warning("Market data for %s (%s) failed: %s", symbol, exchange, exc)
        return None
    name = quote.get("name") or quote["symbol"]
    lines = [f"{name} ({quote['symbol']}) {price_label(quote['date'], exchange)} on {quote['date']}: {quote['close']}."]
    try:
        signal = await _call(client, "get_recommendation", symbol=symbol, exchange=exchange)
        lines.append(f"{signal['text']} {signal['note']}")
        lines.append("The 50-day high and low cover the last 50 trading days; they are not from one date.")
        if outlook:
            history = await _call(client, "get_price_history", symbol=symbol, period="5y", exchange=exchange)
            years = {point["date"][:4]: point for point in history}  # each year's last close
            lines.append("Past closing prices (history, not a forecast): "
                         + ", ".join(f"{p['date']}: {p['close']}" for p in years.values()) + ".")
    except Exception as exc:  # the price alone is still worth having
        log.warning("Market data details for %s failed: %s", symbol, exc)
    return {"title": f"Market data: {name} ({quote['symbol']})",
            "url": f"https://finance.yahoo.com/quote/{quote['symbol']}",
            "content": "\n".join(lines), "published": quote["date"]}


async def lookup(question: str, previous: str | None = None) -> list[dict]:
    """Sources for a price question, else []. A follow-up ("should I buy it?") uses the previous
    question's company."""
    if not API_KEY or not _INTENT.search(question):
        return []
    subject = question
    if not symbols(question) and not company_name(question) and previous \
            and re.search(r"\b(it|its|they|their|them|that company)\b", question, re.IGNORECASE):
        subject = previous
    names, company, exchange = symbols(subject), company_name(subject), _exchange(subject)
    if not names and not company:
        return []
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, headers={
                "Authorization": f"Bearer {API_KEY}", "Accept": "application/json, text/event-stream"}) as client:
            if not names:
                matches = await _call(client, "search_stocks", query=company, exchange=exchange)
                # A one-item list arrives as the item itself from some MCP versions.
                matches = [matches] if isinstance(matches, dict) else matches
                names = [matches[0]["symbol"]] if matches else []
            outlook = web_search.is_outlook(question)
            found = await asyncio.gather(*(_source(client, s, exchange, outlook) for s in names))
    except Exception as exc:
        log.warning("Market data lookup failed: %s", exc)
        return []
    return [source for source in found if source]


def is_enough(question: str) -> bool:
    """Whether market data answers the question without web pages: not for forecasts or news."""
    return not web_search.is_outlook(question) and not _NEEDS_WEB.search(question) \
        and not re.search(r"\b(predict|prediction|target)\b", question, re.IGNORECASE)
