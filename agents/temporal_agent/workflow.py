"""Setup C workflow. The code is deterministic; every side effect is an activity.

Timeouts decide how fast a dead worker is noticed. A short start_to_close
on create_droplet, and heartbeats on the long polling steps, mean a retry
starts within seconds of the restart instead of minutes.
"""
import os
from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from agents.temporal_agent import activities as act

TASK_QUEUE = os.environ.get("TASK_QUEUE", "staging")

QUICK = {"start_to_close_timeout": timedelta(seconds=30)}
LLM = {"start_to_close_timeout": timedelta(seconds=60)}
POLLING = {"start_to_close_timeout": timedelta(minutes=6), "heartbeat_timeout": timedelta(seconds=15)}


@workflow.defn
class StagingWorkflow:
    @workflow.run
    async def run(self, run_id: str) -> str:
        plan = await workflow.execute_activity(act.plan, run_id, **LLM)
        droplet = await workflow.execute_activity(act.create_droplet, args=[run_id, plan], **QUICK)
        dns = await workflow.execute_activity(act.create_dns, args=[run_id, droplet["id"]], **POLLING)
        health_s = await workflow.execute_activity(
            act.wait_health, args=[run_id, dns["ip"], plan["port"]], **POLLING)
        facts = {**plan, "url": dns["fqdn"] or dns["ip"], "healthy_after_s": health_s}
        summary = await workflow.execute_activity(act.summarize, args=[run_id, facts], **LLM)
        await workflow.execute_activity(act.notify_slack, args=[run_id, summary], **QUICK)
        return summary
