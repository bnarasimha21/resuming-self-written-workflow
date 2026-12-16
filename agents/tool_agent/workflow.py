"""Tool-calling agent workflow: the loop is durable, the path is chosen by the model."""
import json
from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from agents.tool_agent import activities as act
    from common.agent_tools import SYSTEM_PROMPT
    from common.run import REQUEST

MAX_TURNS = 15
LLM = {"start_to_close_timeout": timedelta(seconds=60)}
TOOL = {"start_to_close_timeout": timedelta(minutes=6), "heartbeat_timeout": timedelta(seconds=15)}


@workflow.defn
class ToolAgentWorkflow:
    @workflow.run
    async def run(self, run_id: str) -> str:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": REQUEST}]
        for _ in range(MAX_TURNS):
            reply = await workflow.execute_activity(act.agent_turn, args=[run_id, messages], **LLM)
            messages.append(reply)
            if not reply.get("tool_calls"):
                return reply["content"]
            for call in reply["tool_calls"]:
                name, args = call["function"]["name"], json.loads(call["function"]["arguments"])
                result = await workflow.execute_activity(act.call_tool, args=[run_id, name, args], **TOOL)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
        raise RuntimeError(f"agent did not finish in {MAX_TURNS} turns")
