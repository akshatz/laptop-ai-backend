"""Adds a `recommendation` column (BUY / HOLD / SELL) to a CSV of stocks, from the market-data
service's rule-based signal. The model isn't involved: a row is looked up or says why it wasn't."""
import asyncio
import csv
import io
import logging

import httpx

import market_data

log = logging.getLogger(__name__)

MAX_ROWS = 50
# The market-data service allows 60 requests a minute; past that it answers 429.
RATE_LIMIT_WAIT = 60
_SYMBOL_HEADERS = ("symbol", "ticker")
_NAME_HEADERS = ("company", "company name", "stock", "stock name", "name")


async def _call(client: httpx.AsyncClient, tool: str, **arguments):
    try:
        return await market_data._call(client, tool, **arguments)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 429:
            raise
        await asyncio.sleep(RATE_LIMIT_WAIT)
        return await market_data._call(client, tool, **arguments)


async def _recommend(client: httpx.AsyncClient, symbol: str, name: str, exchange: str) -> str:
    try:
        if not symbol:
            if not name:
                return ""
            matches = await _call(client, "search_stocks", query=name, exchange=exchange)
            # A one-item list arrives as the item itself from some MCP versions.
            matches = [matches] if isinstance(matches, dict) else matches
            if not matches:
                return "not found"
            symbol = matches[0]["symbol"]
        return (await _call(client, "get_recommendation", symbol=symbol, exchange=exchange))["action"]
    except Exception as exc:
        log.warning("Recommendation for %s (%s) failed: %s", symbol or name, exchange, exc)
        return "not available"


async def add_recommendations(data: bytes) -> str:
    """The CSV with the column added (or refilled). ValueError for a file it can't use.
    Columns: symbol/ticker, or a company/stock name; optional exchange (default NSE)."""
    if not market_data.API_KEY:
        raise ValueError("Market data isn't set up, so there are no recommendations.")
    try:
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("Not a readable CSV file (save it as CSV UTF-8).")
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise ValueError("The CSV needs a header row and at least one stock.")
    header, rows = rows[0], rows[1:]
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} stocks at a time.")
    columns = [h.strip().lower() for h in header]

    def column(names):
        return next((columns.index(n) for n in names if n in columns), None)

    symbol_at, name_at, exchange_at = column(_SYMBOL_HEADERS), column(_NAME_HEADERS), column(("exchange",))
    if symbol_at is None and name_at is None:
        raise ValueError("No stock column: name one of the headers 'symbol', 'ticker', 'company' or 'stock'.")
    target = column(("recommendation",))
    if target is None:
        target = len(header)
        header = header + ["recommendation"]

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    async with httpx.AsyncClient(timeout=market_data.TIMEOUT, headers={
            "Authorization": f"Bearer {market_data.API_KEY}",
            "Accept": "application/json, text/event-stream"}) as client:
        for row in rows:
            row = row + [""] * (len(header) - len(row))

            def cell(at):
                return row[at].strip() if at is not None else ""

            row[target] = await _recommend(client, cell(symbol_at), cell(name_at), cell(exchange_at).upper() or "NSE")
            writer.writerow(row)
    return out.getvalue()
