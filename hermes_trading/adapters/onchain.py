"""On-chain adapter — free public Glassnode endpoints. Premium key via env."""
import os
from datetime import datetime, timezone

import httpx

SCHEMA_VERSION = "onchain/v1"


class SchemaError(Exception):
    pass


async def fetch() -> dict:
    api_key = os.getenv("GLASSNODE_API_KEY", "")
    base = "https://api.glassnode.com/v1/metrics"

    # NQ=F is a stock-market future — no meaningful on-chain data.
    # Return a neutral stub so the loop doesn't break.
    result = {
        "schema_version": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).isoformat(),
        "note": "on-chain metrics not applicable for NQ=F — stub returned",
        "btc_dominance": None,
        "fear_greed_index": await _fear_greed(),
    }

    if result.get("schema_version") != SCHEMA_VERSION:
        raise SchemaError(f"Schema mismatch: expected {SCHEMA_VERSION}")

    return result


async def _fear_greed() -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get("https://api.alternative.me/fng/?limit=1")
            r.raise_for_status()
            data = r.json()
            return data["data"][0]
    except Exception:
        return None
