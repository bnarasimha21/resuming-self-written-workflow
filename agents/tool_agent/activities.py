"""Tool-calling agent on Temporal: each LLM turn and each tool call is an activity.

The model's replies are recorded in the workflow history. After a crash the
new worker replays them, so the agent takes exactly the same path. Only the
tool call that was in flight runs again, which is why the tools are idempotent.
"""
from temporalio import activity

from common import llm
from common.agent_tools import TOOLS, run_tool


@activity.defn
def agent_turn(run_id: str, messages: list[dict]) -> dict:
    return llm.agent_turn(run_id, messages, TOOLS)


@activity.defn
def call_tool(run_id: str, name: str, args: dict) -> dict:
    return run_tool(run_id, name, args, idempotent=True, heartbeat=activity.heartbeat)


ALL = [agent_turn, call_tool]
