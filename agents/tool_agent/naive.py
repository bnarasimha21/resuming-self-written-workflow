"""Tool-calling agent, naive: a plain loop. A restart starts a new conversation.

The model decides which tools to call and in what order. After a crash the
conversation is gone, so the restarted model sees only the request again.
Whether it checks for existing resources first is up to the model.

    CRASH_AT=after_droplet_api .venv/bin/python -m agents.tool_agent.naive --run-id abc123
    RESUMED=1                  .venv/bin/python -m agents.tool_agent.naive --run-id abc123
"""
import json

from common import llm
from common.agent_tools import SYSTEM_PROMPT, TOOLS, run_tool, tool_message
from common.metrics import log_event
from common.run import REQUEST, parse_args, set_setup

MAX_TURNS = 15


def run(run_id: str) -> str:
    log_event(run_id, "start")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": REQUEST}]
    for _ in range(MAX_TURNS):
        reply = llm.agent_turn(run_id, messages, TOOLS)
        messages.append(reply)
        if not reply.get("tool_calls"):
            log_event(run_id, "done")
            return reply["content"]
        for call in reply["tool_calls"]:
            args = json.loads(call["function"]["arguments"])
            result = run_tool(run_id, call["function"]["name"], args, idempotent=False)
            messages.append(tool_message(call, result))
    raise RuntimeError(f"agent did not finish in {MAX_TURNS} turns")


if __name__ == "__main__":
    args = parse_args()
    set_setup("A-tools")
    print(f"run {args.run_id}: {run(args.run_id)}")
