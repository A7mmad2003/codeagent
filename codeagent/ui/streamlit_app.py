"""Streamlit front-end:  streamlit run codeagent/ui/streamlit_app.py"""
from __future__ import annotations

import json
import uuid
from dataclasses import replace
from pathlib import Path

import streamlit as st
from langgraph.types import Command

from codeagent.config import Settings
from codeagent.context import build_context
from codeagent.events import describe_update
from codeagent.examples import load_examples
from codeagent.graph import build_graph
from codeagent.llm import create_llm
from codeagent.llm.base import LLMError
from codeagent.llm.catalog import rank_models
from codeagent.runner import MemorySaver
from codeagent.sandbox.base import RunnerError
from codeagent.state import initial_state

st.set_page_config(page_title="CodeAgent", layout="wide")
S = st.session_state
S.setdefault("phase", "idle")  # idle | review | done | error
S.setdefault("log", [])
S.setdefault("error", "")


@st.cache_data(ttl=600, show_spinner="Loading available models...")
def fetch_models(provider: str) -> tuple[list[str], str]:
    """(model ids, error message). Cached for 10 minutes so reruns do not hit the API."""
    try:
        base = Settings.from_env()
        return create_llm(replace(base, model=base.model or "placeholder")).list_models(), ""
    except Exception as exc:  # noqa: BLE001  (any failure falls back to a text box)
        return [], str(exc)


def reset() -> None:
    for key in ("graph", "config", "ctx", "payload", "final", "error"):
        S.pop(key, None)
    S.phase, S.log = "idle", []


def advance(inputs) -> None:
    """Stream the graph until it finishes or pauses for human review."""
    graph, config = S.graph, S.config
    with st.status("Agent running...", expanded=True) as status:
        try:
            for update in graph.stream(inputs, config, stream_mode="updates"):
                for node, delta in update.items():
                    if node == "__interrupt__" or not delta:
                        continue
                    line = f"**{node}** - {describe_update(node, delta)}"
                    S.log.append(line)
                    st.markdown(line)
            snapshot = graph.get_state(config)
        except (LLMError, RunnerError) as exc:
            S.error, S.phase = str(exc), "error"
            status.update(label="Failed", state="error")
            return
        if snapshot.next:
            S.payload = snapshot.tasks[0].interrupts[0].value
            S.phase = "review"
            status.update(label="Waiting for your review", state="running")
        else:
            S.final = dict(snapshot.values)
            S.phase = "done"
            status.update(label=f"Finished: {S.final['status']}", state="complete")


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    defaults = Settings.from_env()
    all_models, models_error = fetch_models(defaults.provider)
    show_all = st.checkbox("Also show audio / safety models", value=False, disabled=not all_models)
    options = rank_models(all_models, include_all=show_all)
    if defaults.model and defaults.model not in options:
        options.insert(0, defaults.model)  # keep the model configured in .env selectable
    if options:
        model = st.selectbox(
            "Model", options, index=options.index(defaults.model) if defaults.model in options else 0,
            help=f"Provider: {defaults.provider}. Largest models first. Each model has its own daily quota.",
        )
    else:
        st.warning(f"Could not load the model list ({models_error}). Type a model id instead.")
        model = st.text_input("Model id", defaults.model)
    if st.button("Refresh model list"):
        fetch_models.clear()
        st.rerun()
    max_attempts = st.slider("Max repair attempts", 1, 8, defaults.max_attempts)
    backend = st.selectbox("Sandbox", ["docker", "subprocess"], index=0 if defaults.sandbox_backend == "docker" else 1)
    if backend == "subprocess":
        st.warning("subprocess is NOT isolated. Development only.")
    approval = st.checkbox("Require my approval before delivery", value=True)
    security = st.checkbox("Security scan (Bandit)", value=True)
    secure_prompt = st.checkbox("Ask the model for secure code up front", value=False)
    if st.button("Reset"):
        reset()
        st.rerun()

st.title("CodeAgent")
st.caption("Generate -> test in a sandbox -> security scan -> self-repair -> human approval")

examples = load_examples()
choice = st.selectbox("Example task", ["(write my own)"] + [e["id"] for e in examples])
default_task = next((e["task"] for e in examples if e["id"] == choice), "")
task = st.text_area("Programming task", default_task, height=120, key=f"task_{choice}")

if S.phase == "idle" and st.button("Run agent", type="primary", disabled=not task.strip()):
    try:
        settings = replace(
            defaults, model=model, max_attempts=max_attempts, sandbox_backend=backend,
            require_approval=approval, security_enabled=security, secure_prompting=secure_prompt,
        )
        S.ctx = build_context(settings)
        S.graph = build_graph(S.ctx, checkpointer=MemorySaver())
        S.config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 100}
        S.log = []
        advance(initial_state(task.strip(), settings))
        st.rerun()
    except (LLMError, RunnerError) as exc:
        st.error(str(exc))

# ---------------------------------------------------------------- live log of past steps
if S.phase != "idle" and S.log:
    with st.expander("Agent activity", expanded=S.phase == "review"):
        for line in S.log:
            st.markdown(line)

# ---------------------------------------------------------------- error
if S.phase == "error":
    st.error(S.error)
    if st.button("Dismiss and start over"):
        reset()
        st.rerun()

# ---------------------------------------------------------------- human review
if S.phase == "review":
    p = S.payload
    st.subheader(f"Review (round {p['review_round']})")
    r = p["exec_result"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Tests passed", r["passed_count"])
    c2.metric("Tests failed", r["failed_count"])
    c3.metric("Security findings", len(p["findings"]))
    tab_code, tab_tests, tab_diff, tab_sec = st.tabs(["solution.py", "test_solution.py", "Changes since first draft", "Security"])
    tab_code.code(p["code"], language="python")
    tab_tests.code(p["tests"], language="python")
    tab_diff.code(p["diff_from_first_draft"] or "(no changes)", language="diff")
    if p["findings"]:
        tab_sec.table(p["findings"])
    else:
        tab_sec.success("No findings")
    feedback = st.text_area("Feedback (used only if you request a revision)")
    a, b, c = st.columns(3)
    decision = None
    if a.button("Approve", type="primary"):
        decision = {"action": "approve"}
    if b.button("Request revision", disabled=not feedback.strip()):
        decision = {"action": "revise", "feedback": feedback.strip()}
    if c.button("Abort"):
        decision = {"action": "abort"}
    if decision:
        advance(Command(resume=decision))
        st.rerun()

# ---------------------------------------------------------------- final result
if S.phase == "done":
    final = S.final
    banner = f"Status: {final['status']}  |  files in `{final['output_dir']}`"
    if final["status"] == "PASSED":
        st.success(banner)
    else:
        st.error(banner)
    out_dir = Path(final["output_dir"])
    try:
        meta = json.loads((out_dir / "run.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        meta = {}
    verifies = [h for h in final["history"] if h["type"] == "verify"]
    fixes = [h for h in final["history"] if h["type"] == "fix"]
    llm_stats = meta.get("llm_stats", {})
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Attempts", len(verifies))
    m2.metric("Fixes applied", len(fixes))
    m3.metric("Tests passed", verifies[-1]["tests_passed"] if verifies else 0)
    m4.metric("Security findings", len(final.get("findings", [])))
    m5.metric("LLM calls", llm_stats.get("calls", "-"))
    m6.metric("Duration", f"{meta.get('duration_s', 0):.0f}s")
    d1, d2, d3, _ = st.columns([1, 1, 1, 3])
    d1.download_button("Download solution.py", final["code"], "solution.py")
    d2.download_button("Download test_solution.py", final["tests"], "test_solution.py")
    d3.download_button("Download report.md", (out_dir / "report.md").read_text(encoding="utf-8"), "report.md")
    t1, t2, t3, t4 = st.tabs(["solution.py", "test_solution.py", "Attempts & fixes", "Report"])
    t1.code(final["code"], language="python")
    t2.code(final["tests"], language="python")
    for h in final["history"]:
        if h["type"] == "verify":
            t3.markdown(f"**Attempt {h['attempt']}** - {h['tests_passed']} passed / {h['tests_failed']} failed, "
                        f"blocking security: {', '.join(h['blocking']) or 'none'} -> {'PASS' if h['passed'] else 'FAIL'}")
        else:
            t3.markdown(f"Fix ({h['category']} -> {h['target']}): {h['root_cause']}")
            t3.code(h["diff"] or "(no change)", language="diff")
    t4.markdown((out_dir / "report.md").read_text(encoding="utf-8"))
    if st.button("New task"):
        reset()
        st.rerun()
