"""Setup A: a plain function. No memory, so a restart runs everything again.

    CRASH_AT=after_droplet_api uv run python -m agents.naive.agent --run-id abc123
    RESUMED=1                  uv run python -m agents.naive.agent --run-id abc123
"""
from common import do_tools, llm, slack
from common.crash import crash_point
from common.metrics import log_event
from common.run import REQUEST, parse_args, set_setup


def run(run_id: str) -> str:
    log_event(run_id, "start")
    plan = llm.plan(run_id, REQUEST)                                   # 1. plan (LLM)
    crash_point("after_plan", run_id)

    droplet = do_tools.create_droplet(run_id, plan, idempotent=False)  # 2. Droplet
    crash_point("after_droplet", run_id)

    ip = do_tools.wait_for_ip(droplet["id"])
    fqdn = do_tools.create_dns_record(run_id, ip, idempotent=False)    # 3. DNS
    health_s = do_tools.wait_for_health(run_id, ip, plan["port"])      # 4. health check

    summary = llm.summarize(run_id, {**plan, "url": fqdn or ip,        # 5. summary (LLM)
                                     "healthy_after_s": health_s})
    crash_point("after_summary", run_id)

    slack.notify(run_id, summary)                                      # 6. Slack
    log_event(run_id, "done")
    return summary


if __name__ == "__main__":
    args = parse_args()
    set_setup("A")
    print(f"run {args.run_id}: {run(args.run_id)}")
