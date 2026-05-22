"""Score trades against goal.yaml. Returns float in [-1, +1]."""
import json
from pathlib import Path

import numpy as np
import yaml


def load_trades(trades_path: Path) -> list[dict]:
    if not trades_path.exists():
        return []
    with open(trades_path) as f:
        return [json.loads(line) for line in f if line.strip()]


def compute_sharpe(pnl_pcts: list[float]) -> float:
    if len(pnl_pcts) < 2:
        return 0.0
    arr = np.array(pnl_pcts)
    std = arr.std()
    if std == 0:
        return 0.0
    return float(arr.mean() / std * np.sqrt(252))


def score(trades: list[dict], goal: dict) -> float:
    if not trades:
        return 0.0

    pnl_pcts = [t["pnl_pct"] for t in trades if "pnl_pct" in t]
    if not pnl_pcts:
        return 0.0

    realised_return = sum(pnl_pcts) / 100.0
    target = goal.get("target_return_30d", 0.05)
    max_dd = goal.get("max_drawdown", 0.08)
    min_sharpe = goal.get("min_sharpe", 1.2)
    failure_floor = goal.get("failure_below", -0.04)

    # Return component [-1, 1]
    return_score = min(realised_return / target, 1.0) if target > 0 else 0.0

    # Drawdown component — cumulative worst loss
    cumulative = 0.0
    peak = 0.0
    max_drawdown_seen = 0.0
    for p in pnl_pcts:
        cumulative += p / 100.0
        peak = max(peak, cumulative)
        dd = peak - cumulative
        max_drawdown_seen = max(max_drawdown_seen, dd)

    dd_score = 1.0 - min(max_drawdown_seen / max_dd, 1.0) if max_dd > 0 else 1.0

    # Sharpe component
    sharpe = compute_sharpe(pnl_pcts)
    sharpe_score = min(sharpe / min_sharpe, 1.0) if min_sharpe > 0 else 0.0

    composite = (0.5 * return_score) + (0.3 * dd_score) + (0.2 * sharpe_score)
    composite = max(composite, -1.0)

    # Steeply negative if below failure floor
    if realised_return < failure_floor:
        composite = min(composite, -0.5)

    return round(float(composite), 4)


if __name__ == "__main__":
    state_dir = Path(__file__).parent.parent / "state"
    with open(state_dir / "goal.yaml") as f:
        goal = yaml.safe_load(f)
    trades = load_trades(state_dir / "trades.jsonl")
    s = score(trades, goal)
    print(f"Score: {s:+.4f}  (from {len(trades)} trades)")
