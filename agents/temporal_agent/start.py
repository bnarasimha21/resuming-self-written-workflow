"""Start (or reattach to) the workflow for one run and wait for its result.

    uv run python -m agents.temporal_agent.start --run-id abc123
"""
import asyncio
import os

from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError

from agents.temporal_agent.workflow import TASK_QUEUE, StagingWorkflow
from common.metrics import log_event
from common.run import parse_args, set_setup


async def main(run_id: str) -> str:
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    workflow_id = f"staging-pr-42-{run_id}"
    try:
        handle = await client.start_workflow(StagingWorkflow.run, run_id,
                                             id=workflow_id, task_queue=TASK_QUEUE)
        log_event(run_id, "start", workflow_id=workflow_id)
    except WorkflowAlreadyStartedError:
        handle = client.get_workflow_handle(workflow_id)  # same run ID: reattach, don't restart
    summary = await handle.result()
    log_event(run_id, "done")
    return summary


if __name__ == "__main__":
    args = parse_args()
    set_setup("C")
    print(f"run {args.run_id}: {asyncio.run(main(args.run_id))}")
