"""Macro adapter — free FRED-adjacent data via yfinance proxies."""
import os
from datetime import datetime, timezone

import yfinance as yf

SCHEMA_VERSION = "macro/v1"


class SchemaError(Exception):
    pass


MACRO_TICKERS = {
    "vix": "^VIX",
    "dxy": "DX-Y.NYB",
    "ten_yr_yield": "^TNX",
    "sp500": "^GSPC",
}


async def fetch() -> dict:
    macro = {}
    for name, ticker_sym in MACRO_TICKERS.items():
        try:
            t = yf.Ticker(ticker_sym)
            hist = t.history(period="2d", interval="1d")
            if not hist.empty:
                macro[name] = float(hist["Close"].iloc[-1])
            else:
                macro[name] = None
        except Exception:
            macro[name] = None

    result = {
        "schema_version": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).isoformat(),
        **macro,
    }

    if result.get("schema_version") != SCHEMA_VERSION:
        raise SchemaError(f"Schema mismatch: expected {SCHEMA_VERSION}")

    return result
