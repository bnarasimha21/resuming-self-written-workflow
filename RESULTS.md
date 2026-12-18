# Results: Resuming a Self-Written Workflow

Experiment run on 16 December 2026 (two tool-agent runs completed on 18 December) against real DigitalOcean resources (Droplets, DNS, Slack) with DeepSeek V4.1 Flash on Gradient serverless inference. 90 crash runs for the four main setups and the decide-and-act variant, 40 runs of a tool-calling agent, and 6 runs crashing right after the Slack post (where even Temporal posted twice, 3 of 3). Every run was killed with SIGKILL at a chosen point, restarted with the same run ID, and its leftovers counted by tag. All raw data is in `results/`.

## 1. Summary

When the agent restarted without memory (setup A), 15 of 20 crashes left a duplicate Droplet, and the model chose a different plan on 15 of 20 restarts: 12 of the 15 duplicates were a different size, region or port from the original. When planning and creating happened in one step, all 10 of 10 re-plans differed, so every crash left a second, different Droplet. LangGraph checkpoints (B) leaked only in the dirty window (5 extra Droplets, 5 extra DNS records in 20 runs); adding check-before-create tools (B+) or Temporal with the same tools (C) brought both to zero, with zero extra LLM calls. A tool-calling agent that checked for existing resources on every one of its 20 restarts still duplicated 3 times and forgot its own port choice 11 times; the Temporal version replayed the model's decisions and did neither.

## 2. Plan divergence

The same request, "Spin up a staging environment for PR #42", sent 20 times per model at the default temperature. A plan is a (size, region, port) choice.

| Model | Distinct plans out of 20 | Most common plans |
| --- | --- | --- |
| Claude Sonnet 5.5 | 2 (1 at temperature 1.0) | s-1vcpu-2gb / sgp1 / 8080 (19x), s-1vcpu-2gb / fra1 / 8080 (1x) |
| GPT-6.3 Astra | 3 | s-1vcpu-2gb / fra1 / 8080 (15x), s-1vcpu-2gb / sgp1 / 8080 (4x), s-1vcpu-1gb / fra1 / 8080 (1x) |
| Claude Haiku 5.5 | 4 | s-1vcpu-2gb / blr1 / 8080 (7x), s-1vcpu-2gb / blr1 / 8000 (6x), s-1vcpu-2gb / sgp1 / 8000 (4x) |
| gpt-oss-120b | 5 | s-1vcpu-2gb / sgp1 / 8080 (7x), s-2vcpu-2gb / sgp1 / 8080 (6x), s-2vcpu-2gb / sgp1 / 8000 (4x) |
| **DeepSeek V4.1 Flash** (used for all crash runs) | **7** | s-1vcpu-2gb / sgp1 / 8080 (5x), s-1vcpu-1gb / sgp1 / 8080 (4x), s-1vcpu-1gb / fra1 / 8080 (3x) |

Even the steadiest model changed its mind once in 20, and the models disagree with each other: Sonnet prefers Singapore, GPT-6.3 Frankfurt, Haiku Bangalore.

**Decide-and-act variant (plan and create the Droplet in one LangGraph node, crash after the API call):** 10 of 10 re-plans differed, leaving 10 extra Droplets. The region changed in 7 runs, the size in 6, the port in 1.

Example, run `f13067`: the first attempt planned `s-1vcpu-2gb` in `sgp1` on port 8080 and created that Droplet. The process was killed before the node finished, so LangGraph re-ran the node: the model re-planned `s-1vcpu-1gb` in `fra1` on port 8080 and created a second Droplet in a different continent. Both kept billing; only the second was wired to DNS and announced in Slack.

## 3. Results table

20 crash runs per setup, 5 at each of `after_plan`, `after_droplet_api`, `after_droplet`, `after_dns_api`. A clean run creates 1 Droplet, 1 DNS record, 1 Slack post and makes 2 LLM calls; the table shows what came on top.

| Setup | Extra Droplets | Extra DNS | Extra Slack posts | Extra LLM calls | Total tokens | Plan changed on restart | Median recovery (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A. Naive | 15 | 5 | 0 | 20 | 60,746 | 15/20 | 110.7 |
| B. LangGraph + SqliteSaver | 5 | 5 | 0 | 0 | 37,309 | 0/20 | 99.7 |
| B+. LangGraph + idempotent tools | 0 | 0 | 0 | 0 | 35,933 | 0/20 | 97.3 |
| C. Temporal + idempotent tools | 0 | 0 | 0 | 0 | 40,343 | 0/20 | 99.1 |

Extra Slack posts are 0 here because none of these crash points comes after the Slack post. Crashing right after the post (`after_slack_api`):

| Setup | Runs | Slack posts | Extra Slack posts | Extra Droplets |
| --- | --- | --- | --- | --- |
| A. Naive | 3 | 6 | 3 | 3 |
| C. Temporal + idempotent tools | 3 | 6 | **3** | 0 |

Temporal posted twice in 3 of 3 runs: the `notify_slack` activity was in flight when the worker died, so it ran again. Droplets and DNS stayed at one each. Incoming webhooks have no idempotency key, so this step is at-least-once in every setup. (C recovered in 31 s here: the 30 s `start_to_close_timeout` on that activity.)

**Tool-calling agent** (the LLM gets a goal and five tools and picks which to call, in what order; 10 runs each at `after_droplet_api` and `after_dns_api`):

| Setup | Runs | Extra Droplets | Extra DNS | Restart checked for existing resources first | First health check on the wrong port | LLM turns | Total tokens | Median recovery (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Naive loop | 20 | 3 | 0 | 20/20 | 11/20 | 144 | 151,409 | 311.1 |
| Temporal (each turn and tool call an activity) | 20 | 0 | 0 | n/a (replays) | 0/20 | 100 | 104,960 | 97.1 |

## 4. By crash point

Extra Droplets / extra DNS records, 5 runs per cell.

| Setup | after_plan | after_droplet_api (dirty) | after_droplet (clean) | after_dns_api (dirty) |
| --- | --- | --- | --- | --- |
| A. Naive | 0 / 0 | 5 / 0 | 5 / 0 | 5 / 5 |
| **B. LangGraph** | 0 / 0 | **5 / 0** | 0 / 0 | **0 / 5** |
| B+. LangGraph + idempotent tools | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| C. Temporal + idempotent tools | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

B leaks exactly where the API call succeeded and the checkpoint was not yet written, every time, and never at a clean boundary.

## 5. Cost framing

Extra Droplets multiplied by the monthly list price of the size that was duplicated ($6 s-1vcpu-1gb, $12 s-1vcpu-2gb), at 88 INR per USD, if nobody noticed:

- **A. Naive:** 15 extra Droplets in 20 crashes = $162/month = **14-15k INR per month, about 170k INR per year**.
- **Decide-and-act:** 10 extra Droplets in 10 crashes = $84/month = **7-8k INR per month**.
- **B. LangGraph:** 5 extra Droplets in 20 crashes = $36/month = **3-4k INR per month**.
- **B+ and C:** 0.

That is from one small agent crashing 20 times. A team running many preview environments with a flaky worker leaks at that rate continuously.

## 6. Surprises and gotchas

- **A model that checks first still duplicates.** The naive tool-calling agent called `list_resources` first on 20 of 20 restarts, yet created 3 extra Droplets: it saw the first Droplet still booting, judged it an "incomplete leftover", created a new one, mentioned the leftover in its Slack message, and never deleted it.
- **Checking the world tells you what exists, not what you decided.** In 11 of 20 restarts the naive tool agent no longer knew which port it had chosen (that lived only in the lost conversation), guessed wrong, and waited minutes on a health check that could never pass. Median recovery: 311 s, against 97 s for the Temporal version, which replayed the recorded decision.
- **Temporal does not know a worker died; timeouts do.** After a SIGKILL, Temporal waits for the activity's timeout before retrying. With a 30 s `start_to_close_timeout`, C's median recovery at `after_plan` was 139 s; with a 15 s heartbeat timeout on the polling steps, `after_dns_api` recovered in 72 s. Tune timeouts for recovery speed, not just for slow APIs.
- **The Temporal UI hides the crash.** `ActivityTaskStarted` is written when the attempt finishes and carries the last attempt's start time, so a crashed first attempt looks like a 30 s gap rather than a failure. Look for `attempt: 2`.
- **LangGraph's clean boundary really is clean, with `durability="sync"`.** Crashing after a node is checkpointed leaked nothing in 5 of 5 runs. The leak is entirely inside the node.
- **DigitalOcean allows duplicate A records for the same name.** Two records for `pr-42-<id>.staging` point at two Droplets and DNS round-robins between them: the URL works some of the time.
- **Lookup by tag is immediately consistent.** A Droplet created a second before the crash was always found by `list(tag_name=...)` on restart, which is what makes check-before-create reliable.
- **More tokens with zero extra calls is just reasoning variance.** C used 40k tokens against 36k for B+ with identical call counts; DeepSeek's reasoning length varies run to run.
- **Higher temperature did not make Sonnet more divergent** (1 distinct plan at 1.0 against 2 at the default).
- **API quirks found on the way:** `llama3.3-70b-instruct` is listed in the Gradient model catalog but returns 404 on serverless inference; DeepSeek, a reasoning model, returned empty content at `max_tokens=400` and truncated JSON at 2000 (it needed 8000); a Slack incoming webhook pointed at a DM fails with `messages_tab_disabled` until the app's Messages tab is turned on.
- **Harness gotchas:** `uv run` reports a SIGKILLed child as exit code 1, so the runner calls the venv Python directly to see -9; SIGKILL discards unflushed stdout, so the event log uses `os.write` plus `fsync` per line.
- **A batch script started twice.** Its wait loop matched its own shell, so two copies of the tool-agent batch ran at once, and one copy's cleanup deleted two in-flight Temporal runs of the other. Those two were never recorded; I re-ran one at each crash point on 18 December, so both tool-agent versions have 20 runs. Lesson: run batches one after another, and never run a global cleanup while anything is in flight.

## 7. Code snippets for slides

**Idempotent create** (`common/do_tools.py`):

```python
def create_droplet(run_id, plan, idempotent=False):
    if idempotent:
        existing = droplets_for_run(run_id)        # look up by the run's tag
        if existing:
            return _brief(existing[0])             # already made it: reuse
    droplet = do().droplets.create(body={
        "name": f"pr-42-{run_id}", "size": plan["size"], "region": plan["region"],
        "tags": [TAG, run_tag(run_id)], ...})["droplet"]
    return _brief(droplet)
```

**The LLM plan as a Temporal activity** (`agents/temporal_agent/`):

```python
@activity.defn
def plan(run_id: str) -> dict:
    return llm.plan(run_id, REQUEST)          # result stored in the event history

@workflow.run
async def run(self, run_id: str) -> str:
    plan = await workflow.execute_activity(act.plan, run_id, **LLM)       # replayed, not re-asked
    droplet = await workflow.execute_activity(act.create_droplet, args=[run_id, plan], **QUICK)
```

**The crash injector** (`common/crash.py`):

```python
def crash_point(point: str, run_id: str) -> None:
    if os.environ.get("CRASH_AT") == point and not os.environ.get("RESUMED"):
        log_event(run_id, "crash", point=point)    # fsync'd before we die
        os.kill(os.getpid(), signal.SIGKILL)       # no finally, no handlers: power cord
```

**Where the dirty window is** (`common/do_tools.py`):

```python
droplet = do().droplets.create(body=body)["droplet"]
log_event(run_id, "droplet_created", ...)
crash_point("after_droplet_api", run_id)   # DO has a Droplet; our caller never hears about it
return _brief(droplet)
```

## 8. Assets

| Asset | Path | Status |
| --- | --- | --- |
| DigitalOcean Droplets page after a setup A crash (2 Droplets, run 4c5e20: FRA1 then SGP1) | `assets/do-droplets-setup-a.png` | done |
| Same after setup C (1 Droplet, run 536aa6) | `assets/do-droplets-setup-c.png` | done |
| Temporal UI timeline of a recovered workflow (plan once, create_droplet attempt 2, run 4277e0) | `assets/temporal-timeline.png`, `assets/temporal-history.png` | done |
| Duplicate Slack posts (the two real messages from run 3a1e7b, as logged) | `results/results.jsonl` | in the log, no screenshot |
| Demo clip: setup A and setup C side by side, replayed from the real event logs of runs 4c5e20 and 536aa6 (97 s) | `assets/demo.mp4` | done |
| Raw data | `results/runs.jsonl`, `results/results.jsonl`, `results/plan_divergence.json` | done |
