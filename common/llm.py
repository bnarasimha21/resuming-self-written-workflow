"""LLM calls through DigitalOcean Gradient serverless inference.

Gradient speaks the OpenAI API, so the stock openai client works with a
different base_url. Every call is logged with its token counts, and the
plan call also logs the plan it produced.
"""
import json
import os
import re
from functools import cache

from openai import OpenAI

from common.metrics import log_event

SIZES = {"s-1vcpu-1gb", "s-1vcpu-2gb", "s-2vcpu-2gb"}
REGIONS = {"blr1", "sgp1", "fra1"}
PORTS = {8000, 8080}

PLAN_PROMPT = """You are a DevOps agent. Plan a staging environment for this request:

"{request}"

Pick exactly one value for each field:
- size: s-1vcpu-1gb, s-1vcpu-2gb or s-2vcpu-2gb
- region: blr1, sgp1 or fra1
- port: 8000 or 8080

Reply with JSON only:
{{"size": "...", "region": "...", "port": ..., "reason": "<one sentence>"}}"""

SUMMARY_PROMPT = """Write a one-line Slack status note (max 25 words, no emoji) for this staging environment:
{facts}"""


@cache
def _client() -> OpenAI:
    return OpenAI(base_url="https://inference.do-ai.run/v1", api_key=os.environ["GRADIENT_KEY"])


def model() -> str:
    return os.environ.get("GRADIENT_MODEL", "anthropic-claude-sonnet-5.5")


def _chat(prompt: str, temperature: float | None) -> tuple[str, dict]:
    extra = {} if temperature is None else {"temperature": temperature}
    resp = _client().chat.completions.create(
        model=model(),
        messages=[{"role": "user", "content": prompt}],
        max_tokens=8000,  # reasoning models can spend thousands of tokens thinking first
        **extra,
    )
    usage = {"tokens_in": resp.usage.prompt_tokens, "tokens_out": resp.usage.completion_tokens}
    return resp.choices[0].message.content or "", usage


def parse_plan(text: str) -> dict:
    """Pull the JSON object out of the reply and check every field is allowed."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"no JSON in plan: {text!r}")
    plan = json.loads(match.group())
    plan["port"] = int(plan["port"])
    if plan["size"] not in SIZES or plan["region"] not in REGIONS or plan["port"] not in PORTS:
        raise ValueError(f"plan outside allowed options: {plan}")
    return {k: plan[k] for k in ("size", "region", "port", "reason")}


def plan(run_id: str, request: str, temperature: float | None = None, tries: int = 3) -> dict:
    """Ask for a plan; retry a malformed reply. Failed calls are logged too (ok=False)."""
    for _ in range(tries):
        text, usage = _chat(PLAN_PROMPT.format(request=request), temperature)
        try:
            result = parse_plan(text)
        except (ValueError, KeyError, json.JSONDecodeError):
            log_event(run_id, "llm_call", step="plan", ok=False, raw=text[:200], **usage)
            continue
        log_event(run_id, "llm_call", step="plan", ok=True, plan=result,
                  temperature=temperature, **usage)
        return result
    raise ValueError(f"no valid plan after {tries} tries")


def summarize(run_id: str, facts: dict) -> str:
    text, usage = _chat(SUMMARY_PROMPT.format(facts=json.dumps(facts)), None)
    log_event(run_id, "llm_call", step="summary", **usage)
    return text.strip()


def agent_turn(run_id: str, messages: list[dict], tools: list[dict]) -> dict:
    """One turn of a tool-calling agent. Returns the assistant message as a plain dict
    (JSON-safe, so Temporal can record it) and logs the tools the model chose."""
    resp = _client().chat.completions.create(model=model(), messages=messages, tools=tools,
                                             max_tokens=8000)
    msg = resp.choices[0].message
    calls = [{"id": c.id, "type": "function",
              "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
             for c in (msg.tool_calls or [])]
    log_event(run_id, "llm_call", step="agent_turn", tools=[c["function"]["name"] for c in calls],
              tokens_in=resp.usage.prompt_tokens, tokens_out=resp.usage.completion_tokens)
    reply = {"role": "assistant", "content": msg.content or ""}
    if calls:
        reply["tool_calls"] = calls
    return reply
