"""Setup C worker. Runs the workflows and the (sync) activities on a thread pool.

It hosts both the fixed six-step workflow and the tool-calling agent workflow.

    temporal server start-dev
    CRASH_AT=after_droplet_api uv run python -m agents.temporal_agent.worker   # dies at the point
    RESUMED=1                  uv run python -m agents.temporal_agent.worker   # picks up the work
"""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from agents.temporal_agent.activities import ALL
from agents.temporal_agent.workflow import TASK_QUEUE, StagingWorkflow
from agents.tool_agent.activities import ALL as TOOL_AGENT_ACTIVITIES
from agents.tool_agent.workflow import ToolAgentWorkflow
from common.run import set_setup


async def main() -> None:
    set_setup("C")
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    worker = Worker(client, task_queue=TASK_QUEUE, workflows=[StagingWorkflow, ToolAgentWorkflow],
                    activities=ALL + TOOL_AGENT_ACTIVITIES,
                    activity_executor=ThreadPoolExecutor(max_workers=8))
    print(f"worker listening on task queue {TASK_QUEUE!r}")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
