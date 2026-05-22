"""Reflection cycle — deterministic fallback (--fallback) or Hermes-driven (--hermes)."""
import argparse
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

STATE_DIR = Path(__file__).parent.parent / "state"
HISTORY_DIR = STATE_DIR / "history"
TRADES_FILE = STATE_DIR / "trades.jsonl"
STRATEGY_FILE = STATE_DIR / "strategy.yaml"
HYPOTHESES_FILE = STATE_DIR / "hypotheses.jsonl"


def load_strategy() -> dict:
    with open(STRATEGY_FILE) as f:
        return yaml.safe_load(f)


def load_goal() -> dict:
    with open(STATE_DIR / "goal.yaml") as f:
        return yaml.safe_load(f)


def load_trades(n: int = 25) -> list[dict]:
    if not TRADES_FILE.exists():
        return []
    with open(TRADES_FILE) as f:
        lines = [l for l in f if l.strip()]
    return [json.loads(l) for l in lines[-n:]]


def save_strategy(strategy: dict):
    version = strategy.get("version", "01")
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    archive = HISTORY_DIR / f"v{version.zfill(4)}.yaml"
    shutil.copy(STRATEGY_FILE, archive)

    new_version = str(int(version) + 1).zfill(2)
    strategy["version"] = new_version
    with open(STRATEGY_FILE, "w") as f:
        yaml.dump(strategy, f, default_flow_style=False, sort_keys=False)
    return new_version


def append_hypothesis(hypothesis: dict):
    HYPOTHESES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(HYPOTHESES_FILE, "a") as f:
        f.write(json.dumps(hypothesis) + "\n")


def fallback_reflect():
    """Deterministic rule — changes exactly ONE variable."""
    from hermes_trading.score import score, load_trades as _load_trades

    strategy = load_strategy()
    goal = load_goal()
    trades = _load_trades(TRADES_FILE)
    s = score(trades, goal)

    pnl_pcts = [t["pnl_pct"] for t in trades if "pnl_pct" in t]
    realised = sum(pnl_pcts) / 100.0 if pnl_pcts else 0.0
    max_dd_goal = goal.get("max_drawdown", 0.08)

    cumulative, peak, max_dd_seen = 0.0, 0.0, 0.0
    for p in pnl_pcts:
        cumulative += p / 100.0
        peak = max(peak, cumulative)
        max_dd_seen = max(max_dd_seen, peak - cumulative)

    changed_var = None
    old_val = None
    new_val = None

    if max_dd_seen > max_dd_goal:
        # Tighten stop loss
        changed_var = "stop_loss_pct"
        old_val = strategy["stop_loss_pct"]
        new_val = round(old_val - 0.2, 2)
        strategy["stop_loss_pct"] = new_val
        reasoning = f"Drawdown {max_dd_seen:.2%} exceeded limit {max_dd_goal:.2%} — tightening stop_loss_pct"
    else:
        # Loosen entry threshold to find more trades
        changed_var = "entry.threshold"
        old_val = strategy["entry"]["threshold"]
        new_val = old_val + 2
        strategy["entry"]["threshold"] = new_val
        reasoning = f"Return {realised:.2%} below target — loosening entry threshold to find more setups"

    new_version = save_strategy(strategy)
    hypothesis = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "mode": "fallback",
        "strategy_version": new_version,
        "changed_variable": changed_var,
        "old_value": old_val,
        "new_value": new_val,
        "reasoning": reasoning,
        "score_before": s,
        "trades_evaluated": len(trades),
    }
    append_hypothesis(hypothesis)
    print(f"[fallback] v{new_version}: {changed_var} {old_val} → {new_val}")
    print(f"           {reasoning}")


def hermes_reflect():
    """Hermes-driven reflection — calls hermes subprocess, parses hypothesis, applies it."""
    from hermes_trading.score import score, load_trades as _load_trades

    strategy = load_strategy()
    goal = load_goal()
    trades = load_trades(25)
    s = score(trades, goal)

    prompt = f"""You are reflecting on a paper-trading strategy.

Goal:
{yaml.dump(goal)}

Current strategy (version {strategy['version']}):
{yaml.dump(strategy)}

Last {len(trades)} trades (JSONL):
{chr(10).join(json.dumps(t) for t in trades)}

Current score: {s:+.4f} (range -1 to +1)

Rules:
- Change EXACTLY ONE variable in the strategy
- Output ONLY valid JSON with keys: changed_variable, old_value, new_value, reasoning
- Do not explain anything outside the JSON

Output JSON now:"""

    result = subprocess.run(
        ["hermes", "--json", "--prompt", prompt],
        capture_output=True, text=True, timeout=120
    )
    if result.returncode != 0:
        raise RuntimeError(f"hermes subprocess failed: {result.stderr}")

    hypothesis_raw = json.loads(result.stdout.strip())
    changed_var = hypothesis_raw["changed_variable"]
    new_val = hypothesis_raw["new_value"]

    # Apply the change
    keys = changed_var.split(".")
    target = strategy
    for k in keys[:-1]:
        target = target[k]
    old_val = target[keys[-1]]
    target[keys[-1]] = new_val

    new_version = save_strategy(strategy)
    hypothesis = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "mode": "hermes",
        "strategy_version": new_version,
        "changed_variable": changed_var,
        "old_value": old_val,
        "new_value": new_val,
        "reasoning": hypothesis_raw.get("reasoning", ""),
        "score_before": s,
        "trades_evaluated": len(trades),
    }
    append_hypothesis(hypothesis)
    print(f"[hermes] v{new_version}: {changed_var} {old_val} → {new_val}")
    print(f"         {hypothesis['reasoning']}")


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--fallback", action="store_true")
    group.add_argument("--hermes", action="store_true")
    args = parser.parse_args()

    if args.fallback:
        fallback_reflect()
    else:
        hermes_reflect()


if __name__ == "__main__":
    main()
