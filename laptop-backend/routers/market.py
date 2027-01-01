"""Price history for the chart under a market data answer."""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

import market_data
from models import UserModel
from sessions import current_user

log = logging.getLogger(__name__)
router = APIRouter(prefix="/market", tags=["market"])


@router.get("/history")
async def history(symbol: str = Query(pattern=r"^\^?[A-Za-z0-9&.\-]{1,20}$"),
                  span: Literal["1d", "5d", "1mo", "3mo", "6mo", "ytd", "1y", "5y"] = Query("1d", alias="range"),
                  user: UserModel = Depends(current_user)):
    try:
        if not market_data.API_KEY:
            raise ValueError("MARKET_DATA_API_KEY is not set")
        return await market_data.chart_points(symbol, span)
    except Exception as exc:
        log.warning("Market chart for %s (%s) failed: %s", symbol, span, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="No price data for this range right now.")
