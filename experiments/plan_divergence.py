"""Ask for the same plan 20 times and count how many different plans come back.

    uv run python -m experiments.plan_divergence            # default temperature
    uv run python -m experiments.plan_divergence --temp 1.0
"""
import argparse
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from common import llm
from common.metrics import ROOT
from common.run import REQUEST

OUT = ROOT / "results" / "plan_divergence.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=20)
    parser.add_argument("--temp", type=float, default=None)
    args = parser.parse_args()
    os.environ["SETUP"] = "plan-divergence"

    def one(i: int) -> dict | None:
        try:
            return llm.plan(f"div{i:03d}", REQUEST, args.temp)
        except Exception as e:  # bad JSON or an API error: count it, don't stop
            print(f"  call {i} failed: {str(e)[:120]}")
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(one, range(args.n)))
    plans = [p for p in results if p]

    counts = Counter(f"{p['size']} / {p['region']} / {p['port']}" for p in plans)
    label = "default" if args.temp is None else str(args.temp)
    print(f"model {llm.model()}, temperature {label}: {len(counts)} distinct plans out of {len(plans)}"
          f" ({args.n - len(plans)} failed)")
    for plan, n in counts.most_common():
        print(f"  {n:2d}x  {plan}")

    saved = json.loads(OUT.read_text()) if OUT.exists() else {}
    saved[f"{llm.model()} @ {label}"] = {
        "model": llm.model(), "temperature": label, "n": len(plans), "failed": args.n - len(plans),
        "distinct": len(counts), "counts": dict(counts.most_common()), "plans": plans}
    OUT.write_text(json.dumps(saved, indent=2))


if __name__ == "__main__":
    main()
