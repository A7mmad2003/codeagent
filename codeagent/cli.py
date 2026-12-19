"""Command line interface: run, bench, models, doctor, examples, graph."""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from .config import Settings
from .context import build_context
from .events import describe_update
from .examples import get_example, load_examples
from .llm.base import LLMError
from .runner import run_agent
from .sandbox.base import RunnerError

console = Console()


# --------------------------------------------------------------------------- helpers
def _settings(args) -> Settings:
    return Settings.from_env(
        model=getattr(args, "model", None),
        max_attempts=getattr(args, "max_attempts", None),
        sandbox_backend=getattr(args, "sandbox", None),
        require_approval=True if getattr(args, "approve", False) else None,
        security_enabled=False if getattr(args, "no_security", False) else None,
        secure_prompting=True if getattr(args, "secure_prompt", False) else None,
        output_dir=Path(args.output) if getattr(args, "output", None) else None,
    )


def _on_update(node: str, delta: dict) -> None:
    console.print(f"[bold cyan]{node:>14}[/]  {escape(describe_update(node, delta))}")


def cli_review(payload: dict) -> dict:
    """Interactive approval step (shown when --approve is used)."""
    console.print(Panel(Syntax(payload["code"], "python", line_numbers=True), title="solution.py"))
    result = payload["exec_result"]
    console.print(f"Tests: {result['passed_count']} passed, {result['failed_count']} failed | "
                  f"security findings: {len(payload['findings'])}")
    for f in payload["findings"]:
        console.print(f"  [yellow]{escape(f['test_id'])} {f['severity']}/{f['confidence']} line {f['line']}: {escape(f['message'])}[/]")
    if payload["diff_from_first_draft"].strip():
        console.print(Panel(Syntax(payload["diff_from_first_draft"], "diff"), title="changes since first draft"))
    while True:
        choice = console.input("[bold]Approve?[/] (y)es / (r)evise with feedback / (a)bort > ").strip().lower()
        if choice in {"y", "yes"}:
            return {"action": "approve"}
        if choice in {"a", "abort"}:
            return {"action": "abort"}
        if choice in {"r", "revise"}:
            feedback = console.input("Feedback for the agent > ").strip()
            if feedback:
                return {"action": "revise", "feedback": feedback}


def _resolve_task(args) -> str:
    if args.example:
        return get_example(args.example)["task"]
    if args.file:
        return Path(args.file).read_text(encoding="utf-8").strip()
    if args.task:
        return args.task
    console.print("Describe the programming task (one paragraph), then press Enter:")
    return console.input("> ").strip()


# --------------------------------------------------------------------------- commands
def cmd_run(args) -> int:
    task = _resolve_task(args)
    if not task:
        console.print("[red]No task given.[/]")
        return 2
    ctx = build_context(_settings(args))
    console.print(Panel(task, title=f"Task | model={ctx.settings.model} | sandbox={ctx.runner.name}"))
    final = run_agent(ctx, task, on_update=_on_update, review_handler=cli_review)
    color = "green" if final["status"] == "PASSED" else "red"
    console.print(Panel(f"[{color}]{final['status']}[/]\nOutput: {final['output_dir']}\n"
                        f"LLM calls: {ctx.llm.stats.calls}, tokens: {ctx.llm.stats.total_tokens}",
                        title="Result"))
    return 0 if final["status"] == "PASSED" else 1


def cmd_bench(args) -> int:
    settings = _settings(args)
    if args.baseline:
        settings = replace(settings, max_attempts=1)
    ctx = build_context(settings)
    items = load_examples()
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]
    mode = "one-shot baseline (1 attempt)" if args.baseline else f"agent loop (max {settings.max_attempts} attempts)"
    console.print(f"[bold]Benchmark: {len(items)} tasks, {mode}, model={settings.model}[/]")
    rows = []
    for item in items:
        console.rule(item["id"])
        calls_before, tokens_before = ctx.llm.stats.calls, ctx.llm.stats.total_tokens
        start = time.time()
        try:
            final = run_agent(ctx, item["task"], on_update=_on_update)
            status, attempts = final["status"], final["attempt"]
            first_blocking = any(h["blocking"] for h in final["history"] if h["type"] == "verify")
            first_fail = any(not h["passed"] and h["tests_failed"] for h in final["history"] if h["type"] == "verify")
        except (LLMError, RunnerError) as exc:
            status, attempts, first_blocking, first_fail = f"ERROR: {exc}"[:60], 0, False, False
        rows.append({
            "id": item["id"], "difficulty": item.get("difficulty", ""), "status": status, "attempts": attempts,
            "test_failures": "yes" if first_fail else "no", "security": "yes" if first_blocking else "no",
            "calls": ctx.llm.stats.calls - calls_before, "tokens": ctx.llm.stats.total_tokens - tokens_before,
            "time": f"{time.time() - start:.0f}s",
        })
    header = "| Task | Difficulty | Final status | Attempts | Test failures seen | Security issue caught | LLM calls | Tokens | Time |\n|---|---|---|---|---|---|---|---|---|\n"
    body = "\n".join(
        f"| {r['id']} | {r['difficulty']} | {r['status']} | {r['attempts']} | {r['test_failures']} | {r['security']} | {r['calls']} | {r['tokens']} | {r['time']} |"
        for r in rows
    )
    passed = sum(1 for r in rows if r["status"] == "PASSED")
    summary = f"\n\n**{passed}/{len(rows)} tasks passed** - {mode}, model `{settings.model}`.\n"
    table = header + body + summary
    out_dir = Path(settings.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"bench_{'baseline' if args.baseline else 'agent'}_{time.strftime('%Y%m%d-%H%M%S')}.md"
    out_file.write_text(table, encoding="utf-8")
    console.print(table)
    console.print(f"Saved to {out_file}")
    return 0


def cmd_models(args) -> int:
    settings = _settings(args)
    from .llm import create_llm

    llm = create_llm(Settings.from_env(model="placeholder") if not settings.model else settings)
    if not hasattr(llm, "list_models"):
        console.print("This provider cannot list models.")
        return 1
    from .llm.catalog import rank_models

    console.print("[bold]Chat-capable models available to your account (largest first):[/]"
                  if not args.all else "[bold]All models available to your account:[/]")
    for model_id in rank_models(llm.list_models(), include_all=args.all):
        console.print(f"  {model_id}")
    console.print("\nPick one and set LLM_MODEL=<id> in your .env file.")
    return 0


def cmd_doctor(args) -> int:
    import importlib.util
    import os

    settings = _settings(args)
    table = Table(title="codeagent doctor")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Details", overflow="fold")

    def row(name: str, ok: bool, detail: str = "") -> None:
        table.add_row(name, "[green]OK[/]" if ok else "[red]FAIL[/]", detail)

    row("GROQ_API_KEY", bool(os.environ.get("GROQ_API_KEY", "").strip()), "set in .env or environment")
    row("LLM_MODEL", bool(settings.model), settings.model or "run `python -m codeagent models`")
    for module, label in (("bandit", "bandit"), ("pytest_timeout", "pytest-timeout"), ("langgraph", "langgraph")):
        row(f"package {label}", importlib.util.find_spec(module) is not None)
    try:
        from .sandbox import create_runner

        runner = create_runner(settings)
        problems = runner.healthcheck()
        row(f"sandbox ({settings.sandbox_backend})", not problems, "; ".join(problems) or "ready")
    except RunnerError as exc:
        row(f"sandbox ({settings.sandbox_backend})", False, str(exc))
    console.print(table)
    if args.ping:
        try:
            ctx_llm = build_context(settings, runner=_NullRunner()).llm
            reply = ctx_llm.complete("Reply with the single word OK.", "ping", temperature=0)
            console.print(f"LLM ping: [green]{reply.strip()[:40]}[/]")
        except LLMError as exc:
            console.print(f"LLM ping: [red]{exc}[/]")
    return 0


class _NullRunner:
    name = "none"

    def healthcheck(self):
        return []

    def run_tests(self, code, tests):  # pragma: no cover
        raise RuntimeError("not used")


def cmd_examples(_args) -> int:
    table = Table(title="Example tasks (use: codeagent run --example <id>)")
    for col in ("id", "difficulty", "expected behaviour"):
        table.add_column(col)
    for item in load_examples():
        table.add_row(item["id"], item.get("difficulty", ""), item.get("expects", ""))
    console.print(table)
    return 0


def cmd_graph(_args) -> int:
    from .config import Settings as S
    from .context import Context
    from .graph import build_graph
    from .llm.base import BaseLLM
    from .sandbox import SubprocessRunner
    from .security import SecurityPolicy

    class _Stub(BaseLLM):
        def _chat(self, *a, **k):  # pragma: no cover
            return ""

    s = S(require_approval=True, sandbox_backend="subprocess")
    ctx = Context(s, _Stub("stub"), SubprocessRunner(s), [], SecurityPolicy())
    print(build_graph(ctx).get_graph().draw_mermaid())
    return 0


# --------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codeagent", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--model", help="LLM model id (overrides LLM_MODEL)")
        p.add_argument("--max-attempts", type=int, dest="max_attempts")
        p.add_argument("--sandbox", choices=["docker", "subprocess"], help="execution backend (default: docker)")
        p.add_argument("--no-security", action="store_true", help="disable the Bandit scan")
        p.add_argument("--secure-prompt", action="store_true", help="tell the model to write secure code up front")
        p.add_argument("--output", help="output directory (default: outputs)")

    run = sub.add_parser("run", help="run the agent on one task")
    run.add_argument("task", nargs="?", help="task description (or use --example / --file)")
    run.add_argument("--example", help="id of a bundled example task")
    run.add_argument("--file", help="read the task from a text file")
    run.add_argument("--approve", action="store_true", help="ask for human approval before delivery")
    common(run)
    run.set_defaults(func=cmd_run)

    bench = sub.add_parser("bench", help="run all bundled examples and write a results table")
    bench.add_argument("--baseline", action="store_true", help="one-shot mode: a single attempt, no repair loop")
    bench.add_argument("--only", help="comma-separated example ids")
    common(bench)
    bench.set_defaults(func=cmd_bench)

    models = sub.add_parser("models", help="list models available to your API key")
    models.add_argument("--all", action="store_true", help="include audio / safety / embedding models")
    common(models)
    models.set_defaults(func=cmd_models)

    doctor = sub.add_parser("doctor", help="check the installation")
    doctor.add_argument("--ping", action="store_true", help="also make one tiny LLM call")
    common(doctor)
    doctor.set_defaults(func=cmd_doctor)

    sub.add_parser("examples", help="list bundled example tasks").set_defaults(func=cmd_examples)
    sub.add_parser("graph", help="print the LangGraph workflow as Mermaid").set_defaults(func=cmd_graph)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # consistent output on Windows consoles
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (LLMError, RunnerError, KeyError) as exc:
        console.print(f"[red]Error:[/] {exc}")
        return 2
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/]")
        return 130


if __name__ == "__main__":
    sys.exit(main())
