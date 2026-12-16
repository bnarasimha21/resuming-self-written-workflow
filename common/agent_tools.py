"""Tools for the tool-calling agent: the LLM decides which to call, and when.

Here the workflow really writes itself: the model gets a goal and these
tools, and picks the order (or skips steps). The tools wrap do_tools, so
the `idempotent` flag still decides whether a repeated create duplicates.
"""
import json
from collections.abc import Callable

from common import do_tools, slack
from common.llm import PORTS, REGIONS, SIZES
from common.metrics import log_event

SYSTEM_PROMPT = """You are a DevOps agent that provisions staging environments on DigitalOcean.
Use the tools to fulfil the request. Pick the Droplet size, region and app port yourself.
The environment is done when it has a Droplet, a DNS record, a passing health check,
and a Slack message to the team. When you are done, reply with a one-line summary and no tool calls."""


def _fn(name: str, description: str, properties: dict | None = None) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {},
                       "required": list(properties or {})}}}


TOOLS = [
    _fn("list_resources", "List the Droplets and DNS records that belong to this request."),
    _fn("create_droplet", "Create an Ubuntu Droplet that serves the app on the given port.", {
        "size": {"type": "string", "enum": sorted(SIZES)},
        "region": {"type": "string", "enum": sorted(REGIONS)},
        "port": {"type": "integer", "enum": sorted(PORTS)}}),
    _fn("create_dns_record", "Point the staging DNS name at a Droplet.", {
        "droplet_id": {"type": "integer"}}),
    _fn("check_health", "Wait until the app on a Droplet answers HTTP 200.", {
        "droplet_id": {"type": "integer"}, "port": {"type": "integer"}}),
    _fn("notify_slack", "Post a message to the team's Slack channel.", {
        "text": {"type": "string"}}),
]


def _public_ip(droplet: dict) -> str | None:
    return next((n["ip_address"] for n in droplet["networks"]["v4"] if n["type"] == "public"), None)


def run_tool(run_id: str, name: str, args: dict, idempotent: bool,
             heartbeat: Callable = lambda: None) -> dict:
    """Execute one tool call. Errors go back to the model as data, like a real agent."""
    log_event(run_id, "tool_call", tool=name, args=args)
    try:
        if name == "list_resources":
            return {
                "droplets": [{"id": d["id"], "name": d["name"], "size": d["size_slug"],
                              "region": d["region"]["slug"], "ip": _public_ip(d), "status": d["status"]}
                             for d in do_tools.droplets_for_run(run_id)],
                "dns_records": [{"name": r["name"], "ip": r["data"]}
                                for r in do_tools.dns_records_for_run(run_id)],
            }
        if name == "create_droplet":
            if args["size"] not in SIZES or args["region"] not in REGIONS or int(args["port"]) not in PORTS:
                return {"error": "size, region or port is not one of the allowed values"}
            plan = {"size": args["size"], "region": args["region"], "port": int(args["port"]), "reason": ""}
            return do_tools.create_droplet(run_id, plan, idempotent)
        if name == "create_dns_record":
            ip = do_tools.wait_for_ip(int(args["droplet_id"]), heartbeat=heartbeat)
            return {"fqdn": do_tools.create_dns_record(run_id, ip, idempotent), "ip": ip}
        if name == "check_health":
            ip = do_tools.wait_for_ip(int(args["droplet_id"]), heartbeat=heartbeat)
            seconds = do_tools.wait_for_health(run_id, ip, int(args["port"]), heartbeat=heartbeat)
            return {"healthy": True, "waited_s": seconds}
        if name == "notify_slack":
            slack.notify(run_id, args["text"])
            return {"posted": True}
        return {"error": f"unknown tool {name}"}
    except Exception as e:  # noqa: BLE001 - the model sees the error and decides what to do
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def tool_message(call: dict, result: dict) -> dict:
    return {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)}
