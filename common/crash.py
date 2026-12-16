"""Crash injector: CRASH_AT=<point> makes the process SIGKILL itself there.

SIGKILL cannot be caught, so no finally block, signal handler or framework
hook runs. It is the closest thing to pulling the power cord. The restart
sets RESUMED=1, which turns the injector off.
"""
import os
import signal

from common.metrics import log_event

POINTS = {
    "after_plan",         # plan decided, nothing created yet
    "after_droplet_api",  # dirty window: DO created the Droplet, we saved nothing
    "after_droplet",      # clean boundary: Droplet step finished and recorded
    "after_dns_api",      # dirty window: DNS record exists, we saved nothing
    "after_summary",      # summary written, Slack not posted yet
    "after_slack_api",    # dirty window: Slack has the message, we saved nothing
}


def crash_point(point: str, run_id: str) -> None:
    assert point in POINTS, point
    if os.environ.get("CRASH_AT") == point and not os.environ.get("RESUMED"):
        log_event(run_id, "crash", point=point)
        os.kill(os.getpid(), signal.SIGKILL)
