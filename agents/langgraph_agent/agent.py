"""Setup B: LangGraph with a SQLite checkpointer.

After every node, LangGraph saves the state. On restart it resumes from the
last saved node, so finished steps are not repeated. But a node that dies
after its API call and before the save runs again from the top.

    --idempotent  setup B+: same graph, tools check before create
    --merged      decide-and-act variant: plan and create in one node

    CRASH_AT=after_droplet_api uv run python -m agents.langgraph_agent.agent --run-id abc123
    RESUMED=1                  uv run python -m agents.langgraph_agent.agent --run-id abc123
"""
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from common import do_tools, llm, slack
from common.crash import crash_point
from common.metrics import ROOT, log_event
from common.run import REQUEST, parse_args, set_setup


class State(TypedDict, total=False):
    run_id: str
    plan: dict
    droplet: dict
    ip: str
    fqdn: str | None
    health_s: float
    summary: str


def build_graph(idempotent: bool, merged: bool) -> StateGraph:
    def plan(s: State) -> State:
        return {"plan": llm.plan(s["run_id"], REQUEST)}

    def create_droplet(s: State) -> State:
        crash_point("after_plan", s["run_id"])  # the plan node is checkpointed by now
        return {"droplet": do_tools.create_droplet(s["run_id"], s["plan"], idempotent)}

    def plan_and_create(s: State) -> State:
        # Decide and act in one node, like many tool-calling agents. If this
        # node dies after the API call, the restart asks the model again.
        new_plan = llm.plan(s["run_id"], REQUEST)
        return {"plan": new_plan,
                "droplet": do_tools.create_droplet(s["run_id"], new_plan, idempotent)}

    def create_dns(s: State) -> State:
        crash_point("after_droplet", s["run_id"])  # the Droplet node is checkpointed by now
        ip = do_tools.wait_for_ip(s["droplet"]["id"])
        return {"ip": ip, "fqdn": do_tools.create_dns_record(s["run_id"], ip, idempotent)}

    def health(s: State) -> State:
        return {"health_s": do_tools.wait_for_health(s["run_id"], s["ip"], s["plan"]["port"])}

    def summarize(s: State) -> State:
        facts = {**s["plan"], "url": s["fqdn"] or s["ip"], "healthy_after_s": s["health_s"]}
        return {"summary": llm.summarize(s["run_id"], facts)}

    def notify(s: State) -> State:
        crash_point("after_summary", s["run_id"])
        slack.notify(s["run_id"], s["summary"])
        return {}

    steps = [("plan_and_create", plan_and_create)] if merged else [
        ("plan", plan), ("create_droplet", create_droplet)]
    steps += [("create_dns", create_dns), ("health", health),
              ("summarize", summarize), ("notify", notify)]

    graph = StateGraph(State)
    previous = START
    for name, fn in steps:
        graph.add_node(name, fn)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph


def run(run_id: str, idempotent: bool, merged: bool) -> str:
    db = ROOT / "checkpoints" / f"{run_id}.sqlite"  # one file per run: parallel runs never lock
    db.parent.mkdir(exist_ok=True)
    config = {"configurable": {"thread_id": run_id}}

    with SqliteSaver.from_conn_string(str(db)) as saver:
        graph = build_graph(idempotent, merged).compile(checkpointer=saver)
        saved = graph.get_state(config)
        if saved.next:
            log_event(run_id, "resume", from_node=list(saved.next))
            inputs = None  # None means: continue from the last checkpoint
        else:
            log_event(run_id, "start")
            inputs = {"run_id": run_id}
        # durability="sync": write each checkpoint before the next node starts.
        final = graph.invoke(inputs, config, durability="sync")

    log_event(run_id, "done")
    return final["summary"]


if __name__ == "__main__":
    args = parse_args(idempotent="setup B+: tools check before create",
                      merged="plan and create the Droplet in one node")
    set_setup("B-merged" if args.merged else "B+" if args.idempotent else "B")
    print(f"run {args.run_id}: {run(args.run_id, args.idempotent, args.merged)}")
