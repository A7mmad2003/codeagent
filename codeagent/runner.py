"""Drive the graph, stream updates, and handle human-review interrupts."""
from __future__ import annotations

import uuid
from typing import Callable

from langgraph.types import Command

try:
    from langgraph.checkpoint.memory import InMemorySaver as MemorySaver
except ImportError:  # older langgraph
    from langgraph.checkpoint.memory import MemorySaver

from .context import Context
from .graph import build_graph
from .state import initial_state

UpdateHandler = Callable[[str, dict], None]
ReviewHandler = Callable[[dict], dict]


def run_agent(
    ctx: Context,
    task: str,
    on_update: UpdateHandler | None = None,
    review_handler: ReviewHandler | None = None,
) -> dict:
    """Run the agent to completion and return the final state dict."""
    graph = build_graph(ctx, checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 100}
    inputs = initial_state(task, ctx.settings)
    while True:
        for update in graph.stream(inputs, config, stream_mode="updates"):
            for node, delta in update.items():
                if node != "__interrupt__" and delta and on_update:
                    on_update(node, delta)
        snapshot = graph.get_state(config)
        if not snapshot.next:
            return dict(snapshot.values)
        payload = snapshot.tasks[0].interrupts[0].value
        decision = review_handler(payload) if review_handler else {"action": "approve"}
        inputs = Command(resume=decision)
