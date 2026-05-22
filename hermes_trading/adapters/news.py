"""News adapter — free NewsAPI headlines. Premium key via env."""
import os
from datetime import datetime, timezone

import httpx

SCHEMA_VERSION = "news/v1"


class SchemaError(Exception):
    pass


async def fetch() -> dict:
    api_key = os.getenv("NEWS_API_KEY", "")
    headlines = []

    if api_key:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(
                    "https://newsapi.org/v2/top-headlines",
                    params={"category": "business", "language": "en", "pageSize": 5, "apiKey": api_key},
                )
                r.raise_for_status()
                articles = r.json().get("articles", [])
                headlines = [a["title"] for a in articles]
        except Exception:
            pass

    result = {
        "schema_version": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).isoformat(),
        "headlines": headlines,
        "source": "newsapi" if api_key and headlines else "none",
    }

    if result.get("schema_version") != SCHEMA_VERSION:
        raise SchemaError(f"Schema mismatch: expected {SCHEMA_VERSION}")

    return result
