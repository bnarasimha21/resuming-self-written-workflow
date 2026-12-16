"""Crash-proof event log: one JSON line per LLM call or side effect.

Each line is written with a single unbuffered os.write and then fsync'd,
so an event logged a millisecond before SIGKILL is still on disk when we
count things afterwards. O_APPEND keeps lines from parallel runs intact.
"""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVENTS_FILE = ROOT / "results" / "results.jsonl"


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(record) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def log_event(run_id: str, event: str, **fields) -> None:
    append_jsonl(EVENTS_FILE, {
        "ts": time.time(),
        "setup": os.environ.get("SETUP", "manual"),
        "run_id": run_id,
        "attempt": 2 if os.environ.get("RESUMED") else 1,
        "event": event,
        **fields,
    })


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
