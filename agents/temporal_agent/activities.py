"""Setup C activities. Each step is an activity; Temporal records its result.

When a worker dies, the new worker replays the workflow from the event
history: finished activities (including the LLM plan) return their recorded
result instead of running again. Only the activity that was in flight runs
again, which is why the create steps still need idempotent tools.
"""
from temporalio import activity

from common import do_tools, llm, slack
from common.crash import crash_point
from common.run import REQUEST


@activity.defn
def plan(run_id: str) -> dict:
    return llm.plan(run_id, REQUEST)


@activity.defn
def create_droplet(run_id: str, plan: dict) -> dict:
    crash_point("after_plan", run_id)  # the plan result is in the history by now
    return do_tools.create_droplet(run_id, plan, idempotent=True)


@activity.defn
def create_dns(run_id: str, droplet_id: int) -> dict:
    crash_point("after_droplet", run_id)
    ip = do_tools.wait_for_ip(droplet_id, heartbeat=activity.heartbeat)
    return {"ip": ip, "fqdn": do_tools.create_dns_record(run_id, ip, idempotent=True)}


@activity.defn
def wait_health(run_id: str, ip: str, port: int) -> float:
    return do_tools.wait_for_health(run_id, ip, port, heartbeat=activity.heartbeat)


@activity.defn
def summarize(run_id: str, facts: dict) -> str:
    return llm.summarize(run_id, facts)


@activity.defn
def notify_slack(run_id: str, text: str) -> None:
    crash_point("after_summary", run_id)
    slack.notify(run_id, text)


ALL = [plan, create_droplet, create_dns, wait_health, summarize, notify_slack]
