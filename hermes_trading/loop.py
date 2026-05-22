"""24/7 reliability loop — pulls data, evaluates strategy, paper-trades, logs."""
import asyncio
import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path

import yaml

STATE_DIR = Path(__file__).parent.parent / "state"
TRADES_FILE = STATE_DIR / "trades.jsonl"
HEARTBEAT_FILE = STATE_DIR / "heartbeat.json"

MAX_CONSECUTIVE_FAILURES = 5
RETRY_DELAYS = [1, 2, 4]  # seconds, exponential


async def fetch_with_retry(adapter_fn, name: str) -> dict:
    last_exc = None
    for attempt, delay in enumerate(RETRY_DELAYS + [None]):
        try:
            return await adapter_fn()
        except Exception as exc:
            last_exc = exc
            if delay is not None:
                await asyncio.sleep(delay)
    raise RuntimeError(f"Adapter {name} failed after {len(RETRY_DELAYS)+1} attempts: {last_exc}")


def load_strategy() -> dict:
    with open(STATE_DIR / "strategy.yaml") as f:
        return yaml.safe_load(f)


def compute_rsi(prices: list[float], period: int = 14) -> float:
    if len(prices) < period + 1:
        return 50.0
    deltas = [prices[i] - prices[i - 1] for i in range(1, len(prices))]
    gains = [max(d, 0) for d in deltas[-period:]]
    losses = [abs(min(d, 0)) for d in deltas[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def should_enter(price_data: dict, strategy: dict) -> bool:
    indicator = strategy["entry"]["indicator"]
    threshold = strategy["entry"]["threshold"]
    direction = strategy["entry"]["direction"]
    prices = price_data.get("closes", [])

    if indicator == "rsi":
        rsi = compute_rsi(prices)
        if direction == "long":
            return rsi < threshold
        else:
            return rsi > (100 - threshold)
    return False


def log_trade(trade: dict):
    TRADES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TRADES_FILE, "a") as f:
        f.write(json.dumps(trade) + "\n")


def write_heartbeat(asset: str, strategy_version: str, consecutive_failures: int):
    hb = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "asset": asset,
        "strategy_version": strategy_version,
        "consecutive_failures": consecutive_failures,
        "mode": os.getenv("HERMES_TRADING_MODE", "paper"),
    }
    with open(HEARTBEAT_FILE, "w") as f:
        json.dump(hb, f, indent=2)


async def run_loop(asset: str, goal: dict):
    from hermes_trading.adapters.price import fetch as price_fetch
    from hermes_trading.adapters.onchain import fetch as onchain_fetch
    from hermes_trading.adapters.news import fetch as news_fetch
    from hermes_trading.adapters.macro import fetch as macro_fetch

    consecutive_failures = 0
    open_position: dict | None = None

    while True:
        try:
            strategy = load_strategy()

            price_data = await fetch_with_retry(price_fetch, "price")
            onchain_data = await fetch_with_retry(onchain_fetch, "onchain")
            news_data = await fetch_with_retry(news_fetch, "news")
            macro_data = await fetch_with_retry(macro_fetch, "macro")

            current_price = price_data.get("last_price", 0.0)
            now = datetime.now(timezone.utc).isoformat()

            if open_position is None:
                if should_enter(price_data, strategy):
                    size = strategy.get("position_size_r", 0.5)
                    stop_loss_pct = strategy.get("stop_loss_pct", 2.0)
                    open_position = {
                        "entry_price": current_price,
                        "entry_ts": now,
                        "size_r": size,
                        "stop_loss_price": current_price * (1 - stop_loss_pct / 100),
                        "strategy_version": strategy["version"],
                        "asset": asset,
                    }
                    print(f"[{now}] ENTER long @ {current_price:.2f} stop={open_position['stop_loss_price']:.2f}")
            else:
                stop_hit = current_price <= open_position["stop_loss_price"]
                # Simple exit: close after 5% gain or stop hit
                gain_pct = (current_price - open_position["entry_price"]) / open_position["entry_price"] * 100
                exit_hit = gain_pct >= 5.0

                if stop_hit or exit_hit:
                    reason = "stop_loss" if stop_hit else "take_profit"
                    trade = {
                        **open_position,
                        "exit_price": current_price,
                        "exit_ts": now,
                        "pnl_pct": gain_pct,
                        "reason": reason,
                        "onchain_snapshot": onchain_data,
                        "news_snapshot": news_data,
                        "macro_snapshot": macro_data,
                    }
                    log_trade(trade)
                    print(f"[{now}] EXIT {reason} @ {current_price:.2f} pnl={gain_pct:.2f}%")
                    open_position = None

            write_heartbeat(asset, strategy["version"], consecutive_failures)
            consecutive_failures = 0

        except Exception as exc:
            consecutive_failures += 1
            print(f"Loop error (failure {consecutive_failures}/{MAX_CONSECUTIVE_FAILURES}): {exc}")
            traceback.print_exc()
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                print("Circuit breaker tripped — too many consecutive failures. Halting.")
                raise SystemExit(1)

        await asyncio.sleep(60)
