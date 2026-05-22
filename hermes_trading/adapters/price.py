"""Price adapter — yfinance for NQ=F futures. Premium key overrides via env."""
import os
from datetime import datetime, timezone

import httpx
import yfinance as yf

SCHEMA_VERSION = "price/v1"


class SchemaError(Exception):
    pass


async def fetch() -> dict:
    asset = os.getenv("ASSET_OVERRIDE", "NQ=F")
    api_key = os.getenv("EXCHANGE_API_KEY", "")

    if api_key:
        # Premium path — extend here for ccxt exchange
        raise NotImplementedError("Premium price feed not yet configured.")

    ticker = yf.Ticker(asset)
    hist = ticker.history(period="30d", interval="1d")

    if hist.empty:
        raise SchemaError(f"No price data returned for {asset}")

    closes = hist["Close"].tolist()
    last_price = closes[-1]

    result = {
        "schema_version": SCHEMA_VERSION,
        "asset": asset,
        "ts": datetime.now(timezone.utc).isoformat(),
        "last_price": last_price,
        "closes": closes,
        "high": float(hist["High"].iloc[-1]),
        "low": float(hist["Low"].iloc[-1]),
        "volume": float(hist["Volume"].iloc[-1]),
    }

    if result.get("schema_version") != SCHEMA_VERSION:
        raise SchemaError(f"Schema mismatch: expected {SCHEMA_VERSION}")

    return result
