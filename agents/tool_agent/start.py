"""Start (or reattach to) the tool-calling agent workflow and wait for its result.

    .venv/bin/python -m agents.tool_agent.start --run-id abc123
"""
import asyncio
import os

from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError

from agents.temporal_agent.workflow import TASK_QUEUE
from agents.tool_agent.workflow import ToolAgentWorkflow
from common.metrics import log_event
from common.run import parse_args, set_setup


async def main(run_id: str) -> str:
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    workflow_id = f"tool-agent-pr-42-{run_id}"
    try:
        handle = await client.start_workflow(ToolAgentWorkflow.run, run_id,
                                             id=workflow_id, task_queue=TASK_QUEUE)
        log_event(run_id, "start", workflow_id=workflow_id)
    except WorkflowAlreadyStartedError:
        handle = client.get_workflow_handle(workflow_id)
    summary = await handle.result()
    log_event(run_id, "done")
    return summary


if __name__ == "__main__":
    args = parse_args()
    set_setup("C-tools")
    print(f"run {args.run_id}: {asyncio.run(main(args.run_id))}")
