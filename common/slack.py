"""Slack notification via an incoming webhook.

This is the honest exception: an incoming webhook has no idempotency key
and no way to ask "did I already post this?". It is at-least-once, so a
crash after posting but before recording means a duplicate message.
"""
import os

import httpx

from common.crash import crash_point
from common.metrics import log_event


def notify(run_id: str, text: str) -> None:
    url = os.environ.get("SLACK_WEBHOOK_URL")
    attempt = 2 if os.environ.get("RESUMED") else 1
    message = f"[{os.environ.get('SETUP', 'manual')} run {run_id}, attempt {attempt}] {text}"
    if url:
        httpx.post(url, json={"text": message}, timeout=10).raise_for_status()
    log_event(run_id, "slack_posted", sent=bool(url), text=message)
    crash_point("after_slack_api", run_id)  # the team saw it; the agent never recorded it
