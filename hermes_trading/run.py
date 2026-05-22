"""Entrypoint — reads goal.yaml and starts the trading loop."""
import argparse
import asyncio
import yaml
from pathlib import Path

STATE_DIR = Path(__file__).parent.parent / "state"


def load_goal() -> dict:
    with open(STATE_DIR / "goal.yaml") as f:
        return yaml.safe_load(f)


def parse_args():
    parser = argparse.ArgumentParser(description="Hermes Trading Worker")
    parser.add_argument("--asset", type=str, help="Override asset from goal.yaml")
    return parser.parse_args()


async def main():
    args = parse_args()
    goal = load_goal()
    asset = args.asset or goal["asset"]
    print(f"Booting hermes-trading worker — asset={asset} mode=paper")

    from hermes_trading.loop import run_loop
    await run_loop(asset=asset, goal=goal)


if __name__ == "__main__":
    asyncio.run(main())
