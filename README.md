# Resuming a workflow that writes itself

Durable execution usually assumes you know the steps in advance, but an AI agent decides its next step while it runs. When an agent crashes halfway and restarts, it can choose a different plan from the one that already created servers and DNS records, and it creates them again.

This repo builds one agent three ways, crashes each on purpose against real DigitalOcean resources, and counts what leaks. Companion code for the talk *Resuming a Workflow That Writes Itself* at Inflight Continuum 1.0, Bengaluru, December 2026.

## The agent

Request: *"Spin up a staging environment for PR #42"*.

1. **Plan** (LLM): pick a Droplet size, region and app port, plus a one-sentence reason. Returns JSON.
2. **Create Droplet**: Ubuntu, with cloud-init serving `staging ok` on the planned port.
3. **Create DNS A record**: `pr-42-<run_id>.staging.<DO_DOMAIN>` (skipped if `DO_DOMAIN` is empty).
4. **Health check**: HTTP GET until 200.
5. **Summarize** (LLM): a one-line status note.
6. **Notify Slack**: post through an incoming webhook.

The LLM runs on [DigitalOcean Gradient](https://www.digitalocean.com/products/gradient) serverless inference through the standard `openai` client.

## Four setups

| Setup | How it recovers | What leaks |
| --- | --- | --- |
| **A. Naive** | Plain function. A restart runs everything again. | Everything: Droplets, DNS, Slack, LLM calls. The plan may change. |
| **B. LangGraph + SQLite checkpoints** | Resumes from the last finished node. | Duplicates when the crash lands inside a node, after its API call. |
| **B+. LangGraph + idempotent tools** | Same as B; tools check before they create. | Nothing but Slack. The fix is the pattern, not the framework. |
| **C. Temporal + idempotent tools** | Replays the recorded event history. The plan is never asked again. | Nothing but Slack. |

There is also a **decide-and-act** variant of B, where planning and creating the Droplet happen in one node, the way many tool-calling agents work. A crash after the API call makes the model plan again, and it can create a different Droplet.

## The two fixes

**1. Make every tool safe to call twice.** The agent picks the tools, so idempotency has to live inside them:

```python
def create_droplet(run_id, plan, idempotent=False):
    if idempotent:
        existing = droplets_for_run(run_id)   # look up by the run's tag
        if existing:
            return existing[0]                # already made it: return it
    droplet = do().droplets.create(body={..., "tags": [TAG, f"{TAG}-{run_id}"]})
    ...
```

**2. Record the model's decisions and replay them.** In Temporal, the plan is an activity, so its result is stored in the workflow history. After a crash the new worker reads the old plan instead of asking the model again:

```python
plan = await workflow.execute_activity(act.plan, run_id, **LLM)
droplet = await workflow.execute_activity(act.create_droplet, args=[run_id, plan], **QUICK)
```

**The honest exception: Slack.** An incoming webhook has no idempotency key and no way to ask "did I already post this?", so step 6 stays at-least-once in every setup.

## Results

20 crash runs per setup on real DigitalOcean resources, 5 at each crash point, model DeepSeek V4.1 Flash on Gradient. A clean run makes 1 Droplet, 1 DNS record, 1 Slack post and 2 LLM calls; the table counts what came on top.

| Setup | Extra Droplets | Extra DNS | Extra LLM calls | Plan changed on restart | Median recovery (s) |
| --- | --- | --- | --- | --- | --- |
| A. Naive | 15 | 5 | 20 | 15/20 | 111 |
| B. LangGraph + SqliteSaver | 5 | 5 | 0 | 0/20 | 100 |
| B+. LangGraph + idempotent tools | 0 | 0 | 0 | 0/20 | 97 |
| C. Temporal + idempotent tools | 0 | 0 | 0 | 0/20 | 99 |

- **B leaks only in the dirty window:** all 5 extra Droplets came from crashes right after the Droplet API call, all 5 extra DNS records from crashes right after the DNS call. Clean boundaries leaked nothing.
- **Decide-and-act variant:** 10 of 10 re-plans differed (region changed 7 times, size 6), leaving 10 extra Droplets.
- **Same request, 20 times:** DeepSeek V4.1 Flash produced 7 distinct plans, gpt-oss-120b 5, Claude Haiku 5.5 4, GPT-6.3 Astra 3, Claude Sonnet 5.5 2.
- **Tool-calling agent** (the LLM picks the tools): the naive loop checked for existing resources on 20 of 20 restarts and still created 3 extra Droplets, and forgot its own port choice 11 times. The Temporal version: 0 extra, median recovery 97 s against 311 s.
- **Crash right after the Slack post:** Temporal posted twice in 3 of 3 runs. Webhooks stay at-least-once.

Full numbers, crash-point breakdown and gotchas: [RESULTS.md](RESULTS.md).

## Run it yourself

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), the [Temporal CLI](https://docs.temporal.io/cli), a DigitalOcean account and a Gradient key.

```bash
uv sync
cp .env.example .env        # fill in your values
```

Every resource is tagged `inflight-demo` and `inflight-demo-<run_id>`. **Delete everything afterwards:**

```bash
uv run python -m scripts.cleanup
```

### One run of each setup

A restart passes the same `--run-id`. `CRASH_AT` makes the process `SIGKILL` itself at that point; `RESUMED=1` turns the crash off.

```bash
# A. Naive
CRASH_AT=after_droplet_api .venv/bin/python -m agents.naive.agent --run-id abc123
RESUMED=1                  .venv/bin/python -m agents.naive.agent --run-id abc123

# B. LangGraph  (add --idempotent for B+, --merged for decide-and-act)
CRASH_AT=after_droplet_api .venv/bin/python -m agents.langgraph_agent.agent --run-id abc124
RESUMED=1                  .venv/bin/python -m agents.langgraph_agent.agent --run-id abc124

# C. Temporal: three terminals
temporal server start-dev
CRASH_AT=after_droplet_api .venv/bin/python -m agents.temporal_agent.worker   # dies at the point
.venv/bin/python -m agents.temporal_agent.start --run-id abc125               # waits for the result
RESUMED=1 .venv/bin/python -m agents.temporal_agent.worker                    # restart, it finishes
```

Crash points: `after_plan`, `after_droplet_api` (the Droplet exists but nothing was saved), `after_droplet` (clean boundary), `after_dns_api`, `after_summary`, `after_slack_api`.

### The full experiment

```bash
uv run python -m experiments.plan_divergence           # same request 20 times: how many plans?
./experiments/run_all.sh                               # 90 crash runs, about 1.5 hours
./experiments/run_tools.sh                             # tool-calling agent, 20 runs
.venv/bin/python -m experiments.crash_runner --setup C --points after_slack_api --per-point 3
uv run python -m experiments.report                    # tables in results/report.md
```

Each crash run is started, killed, and restarted with the same run ID. The runner then counts the Droplets and DNS records carrying that run's tag or name, and reads the LLM calls and Slack posts from `results/results.jsonl`, an append-only log that is fsync'd on every write so it survives `SIGKILL`.

## Layout

```
common/      llm.py  do_tools.py  slack.py  crash.py  metrics.py  run.py  agent_tools.py
agents/      naive/  langgraph_agent/  temporal_agent/ (activities, workflow, worker, start)
             tool_agent/ (the LLM picks the tools: naive loop and Temporal workflow)
experiments/ crash_runner.py  plan_divergence.py  report.py  run_all.sh  run_tools.sh
scripts/     cleanup.py
results/     results.jsonl (events)  runs.jsonl (one row per crash run)  report.md
```

## License

MIT, see [LICENSE](LICENSE).
