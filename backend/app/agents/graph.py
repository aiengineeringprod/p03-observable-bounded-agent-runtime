"""LangGraph wiring. Every edge is explicit; a terminal decision in any node routes straight to END."""

from langgraph.graph import END, START, StateGraph

from .act import make_act_node
from .plan import make_plan_node
from .policy import make_policy_node
from .runtime import RuntimeDeps
from .state import RunState
from .validate import make_validate_node
from .verify import make_verify_node

NODES = ("plan", "validate", "authorize", "act", "verify")
# LangGraph counts supersteps; each planner step costs up to five. The budgets bound the run long before this.
RECURSION_LIMIT = 500


def _route(state: RunState) -> str:
    if state.get("terminal"):
        return END
    return state.get("next") or END


def build_graph(deps: RuntimeDeps):
    graph = StateGraph(RunState)
    graph.add_node("plan", make_plan_node(deps))
    graph.add_node("validate", make_validate_node(deps))
    graph.add_node("authorize", make_policy_node(deps))
    graph.add_node("act", make_act_node(deps))
    graph.add_node("verify", make_verify_node(deps))
    graph.add_edge(START, "plan")
    targets = {name: name for name in NODES} | {END: END}
    for source in NODES:
        graph.add_conditional_edges(source, _route, targets)
    return graph.compile()
