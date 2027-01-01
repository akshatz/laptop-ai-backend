"""Adds a `recommendation` column (BUY / HOLD / SELL) to a CSV of stocks, from the market-data
service's rule-based signal. The model isn't involved: a row is looked up or says why it wasn't."""
import asyncio
import csv
import io
import logging

import httpx
from mcp import ClientSession

import market_data

log = logging.getLogger(__name__)

MAX_ROWS = 50
# The market-data service allows 60 requests a minute; past that it answers 429.
RATE_LIMIT_WAIT = 60
_SYMBOL_HEADERS = ("symbol", "ticker")
_NAME_HEADERS = ("company", "company name", "stock", "stock name", "name")


async def _recommend(mcp: ClientSession, symbol: str, name: str, exchange: str) -> str:
    try:
        if not symbol:
            if not name:
                return ""
            matches = await market_data._call(mcp, "search_stocks", query=name, exchange=exchange)
            # A one-item list arrives as the item itself from some MCP versions.
            matches = [matches] if isinstance(matches, dict) else matches
            if not matches:
                return "not found"
            symbol = matches[0]["symbol"]
        return (await market_data._call(mcp, "get_recommendation", symbol=symbol, exchange=exchange))["action"]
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

    rows = [row + [""] * (len(header) - len(row)) for row in rows]

    def cell(row, at):
        return row[at].strip() if at is not None else ""

    await _fill(rows, target, lambda row: (cell(row, symbol_at), cell(row, name_at),
                                           cell(row, exchange_at).upper() or "NSE"))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerows([header, *rows])
    return out.getvalue()


async def _fill(rows: list[list[str]], target: int, stock) -> None:
    """Sets each row's recommendation over one session, opening a new one after an HTTP error: a
    rate limit is waited out once per row, anything else marks the row "not available"."""
    done, waited = 0, False
    while done < len(rows):
        try:
            async with market_data.session() as mcp:
                while done < len(rows):
                    rows[done][target] = await _recommend(mcp, *stock(rows[done]))
                    done, waited = done + 1, False
        except Exception as exc:
            if done >= len(rows):
                return
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429 and not waited:
                waited = True
                await asyncio.sleep(RATE_LIMIT_WAIT)
                continue
            log.warning("Recommendation for row %d failed: %s", done + 1, exc)
            rows[done][target] = "not available"
            done, waited = done + 1, False
