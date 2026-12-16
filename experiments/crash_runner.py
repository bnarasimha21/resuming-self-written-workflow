"""Crash a setup on purpose, restart it, and count what leaked.

Each run gets a fresh run ID and goes:
  1. start with CRASH_AT=<point> and let it SIGKILL itself
  2. restart with RESUMED=1 and the same run ID, wait for it to finish
  3. count Droplets and DNS records carrying the run's tag or name
  4. read the run's events from the log, append one row to runs.jsonl
  5. delete the run's resources (unless --keep)

    uv run python -m experiments.crash_runner --setup A --per-point 5 --parallel 2
    uv run python -m experiments.crash_runner --setup B-merged --points after_droplet_api --per-point 10
"""
import argparse
import os
import signal
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from common import do_tools
from common.metrics import EVENTS_FILE, ROOT, append_jsonl, read_jsonl
from common.run import new_run_id

RUNS_FILE = ROOT / "results" / "runs.jsonl"
TRIAL_FILE = ROOT / "results" / "trial_runs.jsonl"  # shakedown runs, kept out of the report
LOG_DIR = ROOT / "results" / "logs"
PY = sys.executable
DEFAULT_POINTS = ["after_plan", "after_droplet_api", "after_droplet", "after_dns_api"]

COMMANDS = {
    "A": ["-m", "agents.naive.agent"],
    "B": ["-m", "agents.langgraph_agent.agent"],
    "B+": ["-m", "agents.langgraph_agent.agent", "--idempotent"],
    "B-merged": ["-m", "agents.langgraph_agent.agent", "--merged"],
    "A-tools": ["-m", "agents.tool_agent.naive"],
}
TEMPORAL_STARTERS = {"C": "agents.temporal_agent.start", "C-tools": "agents.tool_agent.start"}


def _log(run_id: str, name: str):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return open(LOG_DIR / f"{run_id}-{name}.log", "w")


def _run_process_setup(setup: str, run_id: str, env: dict) -> tuple[int, int]:
    """A and B: the agent is one process. Run it, let it crash, run it again."""
    cmd = [PY, *COMMANDS[setup], "--run-id", run_id]
    with _log(run_id, "1") as out:
        first = subprocess.run(cmd, env=env, stdout=out, stderr=out, cwd=ROOT, timeout=900)
    if first.returncode != -signal.SIGKILL:
        return first.returncode, None  # never reached the crash point: nothing to recover
    with _log(run_id, "2") as out:
        second = subprocess.run(cmd, env={**env, "RESUMED": "1"}, stdout=out, stderr=out,
                                cwd=ROOT, timeout=900)
    return first.returncode, second.returncode


def _run_temporal(run_id: str, env: dict, starter_module: str) -> tuple[int, int]:
    """C: the starter waits for the result while we kill and replace the worker.

    Each run gets its own task queue, so parallel runs never share a worker.
    """
    env = {**env, "TASK_QUEUE": f"staging-{run_id}"}
    worker_cmd = [PY, "-m", "agents.temporal_agent.worker"]
    with _log(run_id, "worker1") as w1, _log(run_id, "worker2") as w2, _log(run_id, "start") as st:
        worker = subprocess.Popen(worker_cmd, env=env, stdout=w1, stderr=w1, cwd=ROOT)
        starter = subprocess.Popen([PY, "-m", starter_module, "--run-id", run_id],
                                   env=env, stdout=st, stderr=st, cwd=ROOT)
        deadline = time.time() + 900
        while worker.poll() is None and starter.poll() is None and time.time() < deadline:
            time.sleep(1)
        if worker.poll() is None:  # finished (or timed out) without reaching the crash point
            worker.terminate()
            worker.wait()
            return 0, starter.poll()
        first = worker.returncode
        worker = subprocess.Popen(worker_cmd, env={**env, "RESUMED": "1"},
                                  stdout=w2, stderr=w2, cwd=ROOT)
        try:
            second = starter.wait(timeout=900)
        finally:
            worker.terminate()
            worker.wait()
    return first, second


def summarize_run(run_id: str) -> dict:
    """Turn the run's events into the numbers the report needs."""
    events = [e for e in read_jsonl(EVENTS_FILE) if e["run_id"] == run_id]
    of = lambda name: [e for e in events if e["event"] == name]
    all_calls = of("llm_call")
    llm_calls = [e for e in all_calls if e.get("ok", True)]  # malformed replies counted separately
    plans = [e["plan"] for e in llm_calls if e["step"] == "plan"]
    crash, done = of("crash"), of("done")
    tools = {a: [e["tool"] for e in of("tool_call") if e["attempt"] == a] for a in (1, 2)}
    restart = tools[2]
    creates = [{k: e[k] for k in ("size", "region", "port")} for e in of("droplet_created")]
    if not plans:  # tool-calling agent: the plan is whatever create_droplet was called with
        plans = creates
    return {
        "tool_sequence": tools,
        "restart_checked_first": bool(restart) and "list_resources" in restart and (
            "create_droplet" not in restart
            or restart.index("list_resources") < restart.index("create_droplet")),
        "llm_calls": len(llm_calls),
        "llm_malformed": len(all_calls) - len(llm_calls),
        "tokens": sum(e["tokens_in"] + e["tokens_out"] for e in all_calls),
        "plans": plans,
        "plan_changed": len({(p["size"], p["region"], p["port"]) for p in plans}) > 1,
        "droplets_created": creates,
        "slack_posts": len(of("slack_posted")),
        "recovery_s": round(done[-1]["ts"] - crash[0]["ts"], 1) if crash and done else None,
    }


def run_one(setup: str, point: str, keep: bool, trial: bool = False) -> dict:
    run_id = new_run_id()
    env = {k: v for k, v in os.environ.items() if k != "RESUMED"}
    env.update(SETUP=setup, CRASH_AT=point)
    started = time.time()
    if setup in TEMPORAL_STARTERS:
        rc1, rc2 = _run_temporal(run_id, env, TEMPORAL_STARTERS[setup])
    else:
        rc1, rc2 = _run_process_setup(setup, run_id, env)

    row = {"setup": setup, "run_id": run_id, "crash_at": point,
           "crashed": rc1 == -signal.SIGKILL, "finished": rc2 == 0,
           **do_tools.count_resources(run_id), "dns_expected": int(bool(os.environ.get("DO_DOMAIN"))),
           **summarize_run(run_id),
           "wall_s": round(time.time() - started, 1)}
    append_jsonl(TRIAL_FILE if trial else RUNS_FILE, row)
    if not keep:
        do_tools.delete_run(run_id)
    status = "ok" if row["crashed"] and row["finished"] else f"PROBLEM rc={rc1},{rc2}"
    print(f"[{setup} {point} {run_id}] {status}: droplets={row['droplets']} dns={row['dns']} "
          f"slack={row['slack_posts']} llm={row['llm_calls']} plan_changed={row['plan_changed']} "
          f"recovery={row['recovery_s']}s", flush=True)
    return row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", required=True, choices=[*COMMANDS, *TEMPORAL_STARTERS])
    parser.add_argument("--points", default=",".join(DEFAULT_POINTS))
    parser.add_argument("--per-point", type=int, default=5)
    parser.add_argument("--parallel", type=int, default=2)
    parser.add_argument("--keep", action="store_true", help="leave resources for screenshots")
    parser.add_argument("--trial", action="store_true", help="write to trial_runs.jsonl, not the report")
    args = parser.parse_args()

    # Interleave points so a slow API minute doesn't land on one crash point.
    jobs = [p for _ in range(args.per_point) for p in args.points.split(",")]
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        rows = list(pool.map(lambda p: run_one(args.setup, p, args.keep, args.trial), jobs))

    recoveries = [r["recovery_s"] for r in rows if r["recovery_s"] is not None]
    print(f"\n{args.setup}: {len(rows)} runs, "
          f"{sum(r['crashed'] and r['finished'] for r in rows)} crashed and recovered, "
          f"median recovery {statistics.median(recoveries) if recoveries else 'n/a'}s")


if __name__ == "__main__":
    main()
