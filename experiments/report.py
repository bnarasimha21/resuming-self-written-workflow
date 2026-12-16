"""Turn results/runs.jsonl and plan_divergence.json into markdown tables.

    uv run python -m experiments.report   # prints and writes results/report.md

A clean run creates 1 Droplet, 1 DNS record (if DO_DOMAIN is set), posts
1 Slack message and makes 2 LLM calls (plan, summary). Anything above
that is "extra".
"""
import json
import statistics
from collections import defaultdict

from common.metrics import ROOT, read_jsonl
from experiments.crash_runner import DEFAULT_POINTS, RUNS_FILE

SETUPS = ["A", "B", "B+", "C"]
# DigitalOcean list prices (USD/month). Rate is an approximation, adjust if needed.
PRICE_USD = {"s-1vcpu-1gb": 6, "s-1vcpu-2gb": 12, "s-2vcpu-2gb": 18}
USD_TO_INR = 88


def extras(r: dict) -> dict:
    return {
        "droplets": r["droplets"] - 1,
        "dns": r["dns"] - r["dns_expected"],
        "slack": r["slack_posts"] - 1,
        "llm": r["llm_calls"] - 2,
        "extra_usd": sum(PRICE_USD[d["size"]] for d in r["droplets_created"][1:]),
    }


def setup_row(rows: list[dict]) -> list:
    ex = [extras(r) for r in rows]
    rec = [r["recovery_s"] for r in rows if r["recovery_s"] is not None]
    return [
        sum(e["droplets"] for e in ex), sum(e["dns"] for e in ex), sum(e["slack"] for e in ex),
        sum(e["llm"] for e in ex), sum(r["tokens"] for r in rows),
        f"{sum(r['plan_changed'] for r in rows)}/{len(rows)}",
        round(statistics.median(rec), 1) if rec else "n/a",
    ]


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def inr_short(inr: float) -> str:
    k = inr / 1000
    return f"{k:.1f}k INR" if k < 10 else f"{round(k)}k INR"


def main() -> None:
    runs = [r for r in read_jsonl(RUNS_FILE) if r["crashed"] and r["finished"]]
    slack_runs = [r for r in runs if r["crash_at"] == "after_slack_api"]  # reported on their own
    by_setup = defaultdict(list)
    for r in runs:
        if r["crash_at"] != "after_slack_api":
            by_setup[r["setup"]].append(r)
    out = []

    out.append("## Results by setup\n")
    out.append(table(
        ["Setup", "Runs", "Extra Droplets", "Extra DNS", "Extra Slack posts", "Extra LLM calls",
         "Total tokens", "Plan changed on restart", "Median recovery (s)"],
        [[s, len(by_setup[s]), *setup_row(by_setup[s])] for s in SETUPS if by_setup[s]]))

    out.append("\n## Extra Droplets / extra DNS by crash point\n")
    out.append(table(["Setup", *DEFAULT_POINTS], [
        [s, *[(lambda rs: f"{sum(extras(r)['droplets'] for r in rs)} / {sum(extras(r)['dns'] for r in rs)}"
               f" ({len(rs)} runs)")([r for r in by_setup[s] if r["crash_at"] == p])
              for p in DEFAULT_POINTS]]
        for s in SETUPS if by_setup[s]]))

    merged = by_setup.get("B-merged", [])
    if merged:
        changed = [r for r in merged if r["plan_changed"]]
        out.append(f"\n## Decide-and-act variant\n\n{len(changed)} of {len(merged)} re-plans differed. "
                   f"Extra Droplets: {sum(extras(r)['droplets'] for r in merged)}.")
        for r in changed[:3]:
            out.append(f"- run {r['run_id']}: plans {[(p['size'], p['region'], p['port']) for p in r['plans']]}, "
                       f"created {[(d['size'], d['region']) for d in r['droplets_created']]}")

    tool_setups = [s for s in ("A-tools", "C-tools") if by_setup.get(s)]
    if tool_setups:
        out.append("\n## Tool-calling agent (the LLM picks which tools to call)\n")
        rows = []
        for s in tool_setups:
            rs = by_setup[s]
            rec = [r["recovery_s"] for r in rs if r["recovery_s"] is not None]
            rows.append([s, len(rs), sum(extras(r)["droplets"] for r in rs), sum(extras(r)["dns"] for r in rs),
                         sum(extras(r)["slack"] for r in rs), sum(r["llm_calls"] for r in rs),
                         sum(r["tokens"] for r in rs),
                         f"{sum(r['restart_checked_first'] for r in rs)}/{len(rs)}",
                         f"{sum(r['plan_changed'] for r in rs)}/{len(rs)}",
                         round(statistics.median(rec), 1) if rec else "n/a"])
        out.append(table(["Setup", "Runs", "Extra Droplets", "Extra DNS", "Extra Slack posts", "LLM turns",
                          "Total tokens", "Restart checked first", "Plan changed", "Median recovery (s)"], rows))
        for s in tool_setups:
            for r in by_setup[s][:2]:
                seq = r["tool_sequence"]
                out.append(f"- {s} run {r['run_id']} ({r['crash_at']}): attempt 1 {seq['1']}, restart {seq['2']}")

    if slack_runs:
        out.append("\n## Crash right after the Slack post (after_slack_api)\n")
        out.append(table(["Setup", "Runs", "Slack posts", "Extra Slack posts", "Extra Droplets"], [
            [s, len(rs), sum(r["slack_posts"] for r in rs), sum(extras(r)["slack"] for r in rs),
             sum(extras(r)["droplets"] for r in rs)]
            for s in ("A", "C") if (rs := [r for r in slack_runs if r["setup"] == s])]))

    out.append("\n## Cost if nobody noticed\n")
    for s in [*SETUPS, "B-merged", "A-tools", "C-tools"]:
        usd = sum(extras(r)["extra_usd"] for r in by_setup.get(s, []))
        n = sum(extras(r)["droplets"] for r in by_setup.get(s, []))
        if by_setup.get(s):
            out.append(f"- {s}: {n} extra Droplets = ${usd}/month = {inr_short(usd * USD_TO_INR)} per month, "
                       f"{inr_short(usd * USD_TO_INR * 12)} per year")

    div_file = ROOT / "results" / "plan_divergence.json"
    if div_file.exists():
        out.append("\n## Plan divergence\n")
        for d in json.loads(div_file.read_text()).values():
            top = ", ".join(f"{plan} ({n}x)" for plan, n in list(d["counts"].items())[:3])
            out.append(f"- {d['model']}, temperature {d['temperature']}: {d['distinct']} distinct plans "
                       f"out of {d['n']}. Top: {top}")

    text = "\n".join(out) + "\n"
    (ROOT / "results" / "report.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
