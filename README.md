# CodeAgent - an AI programming assistant that tests and security-checks its own code

> *AI-generated code that has been tested and security-scanned before you see it.*

Project 9 of the **Advanced AI** course: *an agent that analyzes a problem, generates code, runs tests and proposes corrections.* Built with **LangGraph**, an LLM (Groq), and Python tools (pytest, Bandit, Docker).

## Demo

<video controls width="100%">
  <source src="https://raw.githubusercontent.com/A7mmad2003/codeagent/main/docs/demo.mp4" type="video/mp4">
</video>

[Open or download the demo video](docs/demo.mp4).

## 1. Description and objectives

You describe a programming task in plain language. The agent:

1. **analyzes** it into a structured specification,
2. **writes a pytest suite from the specification alone**, then **writes the solution**,
3. **runs the tests in an isolated Docker container** and **scans the code with Bandit**,
4. if anything fails, **diagnoses** the cause, **patches** the code, and re-runs, within a bounded loop,
5. optionally asks a **human to approve** the result (or send it back with feedback),
6. delivers `solution.py`, `test_solution.py` and a Markdown **run report** (attempts, errors, diffs, security findings).

**Objectives**

- Show a real agent loop (observe results, decide, act), not a one-shot prompt.
- Never trust generated code: it only ever runs inside a locked-down container, and it is security-scanned before delivery.
- Keep every run explainable and reproducible from its report.

## 2. Architecture

```mermaid
flowchart TD
    START([task]) --> analyze["<b>analyze</b><br/>task to structured spec"]
    analyze --> gen_tests["<b>generate_tests</b><br/>separate LLM call, sees the spec only"]
    gen_tests --> gen_code["<b>generate_code</b><br/>sees spec + test names only"]
    gen_code --> verify["<b>verify</b><br/>syntax check, Bandit scan,<br/>pytest in Docker sandbox"]
    verify -->|"tests pass and no blocking finding"| approval{human approval<br/>enabled?}
    verify -->|"fail, attempts left"| diagnose["<b>diagnose</b><br/>classify failure + root cause"]
    verify -->|"attempt limit reached"| report
    diagnose --> fix["<b>fix</b><br/>patch code (or tests) + keep diff"]
    fix --> verify
    approval -->|no| report
    approval -->|yes| review["<b>human_review</b><br/>LangGraph interrupt"]
    review -->|approve| report
    review -->|"revise + feedback"| diagnose
    review -->|abort| report
    report["<b>report</b><br/>solution.py, test_solution.py,<br/>report.md, run.json"] --> END([done])
```

`python -m codeagent graph` prints the exact Mermaid diagram generated from the compiled LangGraph.

### Nodes

| Node | What it does | Uses LLM? |
|---|---|---|
| `analyze` | Turns the task into a Pydantic `Spec` (entrypoints, signatures, requirements, edge cases). Open details are decided explicitly so tests and code agree. | yes (JSON) |
| `generate_tests` | Writes the pytest suite **from the spec only**, in a separate call, so tests cannot mirror bugs of the solution. A quality gate (AST) checks imports, test count and assertions and re-asks if needed. | yes |
| `generate_code` | Writes `solution.py` from the spec and the *names* of the tests. | yes |
| `verify` | `ast` syntax check, Bandit scan (host, static), then `pytest` in the sandbox. Computes pass / retry / give up. | no |
| `diagnose` | Classifies the failure **in code** (syntax, timeout, runtime, assertion, security). Syntax and security cases are fully deterministic; the rest use one small LLM call for root cause and *which file is wrong* (code or tests). | partly |
| `fix` | Rewrites the one file named by the diagnosis, stores a unified diff. Guard: a test edit is **rejected** if it removes tests or assertions. If the same failure repeats, the prompt demands a different approach. | yes |
| `human_review` | Pauses the graph with `interrupt()`; resume with approve / revise (feedback re-enters the loop) / abort. | no |
| `report` | Writes all outputs to `outputs/<timestamp>_<task>/`. | no |

The only decision logic is two routing functions in `codeagent/graph.py`.

### Shared state
`task, spec, tests, code, exec_result, findings, blocking, diagnosis, attempt, max_attempts, cycle, test_edits, review_rounds, human_feedback, history, notes, status`. All values are plain JSON types, so checkpoints and `run.json` stay simple. Final `status` is `PASSED`, `FAILED_MAX_ATTEMPTS` or `REJECTED_BY_HUMAN`.

### Technologies

| Concern | Choice |
|---|---|
| Orchestration | LangGraph (state machine, conditional edges, checkpointer, `interrupt`) |
| LLM | Groq cloud API behind a small provider interface (`BaseLLM`), so other providers can be registered |
| Structured output | Pydantic schemas in the prompt + JSON mode + validate-and-retry; code is read from fenced blocks |
| Sandbox | Docker via the Docker SDK (files copied in with the API, no bind mounts) |
| Testing / quality | pytest, pytest-timeout, AST-based test-quality checks |
| Security scan | Bandit (`--ignore-nosec`) with a severity policy |
| Interfaces | CLI (Rich) and Streamlit |

## 3. Security model

Generated code is **untrusted**. It never runs on the host in the default configuration.

**Per run, the container has:** no network, read-only root filesystem, a tmpfs work dir, non-root user (uid 1000), all Linux capabilities dropped, `no-new-privileges`, memory (256 MB), CPU (1) and PID limits, a per-test timeout, an in-container `timeout`, and a host-side watchdog that kills the container. It is destroyed after every run.

**Why no silent fallback:** if Docker is unreachable the agent stops with a clear error. The `subprocess` backend exists only for development (`--sandbox subprocess`) and is labelled as not isolated.

**Bandit policy:** HIGH severity always blocks; MEDIUM blocks when confidence is MEDIUM or HIGH; LOW is reported only. `# nosec` comments are ignored (`--ignore-nosec`), so the model cannot "fix" a finding by silencing it. The scan runs on the solution only (tests would trigger `assert` warnings everywhere) and is static: nothing is executed by Bandit.

**Anti-cheating for tests:** tests come from the spec alone; fixes may not delete tests or assertions; the number of test edits per run is capped; the report shows every diff.

## 4. Installation

Requirements: Python 3.10+, Docker (Docker Desktop on Windows, with WSL integration if you use WSL), and a [Groq API key](https://console.groq.com).

It works the same on **native Windows (PowerShell)** and **WSL/Linux**. The Docker runner talks to the Docker daemon through its API and passes no host paths, so there are no path-translation issues.

```bash
git clone <your-repo-url> codeagent && cd codeagent

# Linux / WSL / macOS
python3 -m venv .venv && source .venv/bin/activate
# Windows PowerShell
#   py -m venv .venv ; .venv\Scripts\Activate.ps1

pip install -e ".[ui]"

cp .env.example .env          # Windows: copy .env.example .env
# edit .env: set GROQ_API_KEY

python -m codeagent models    # lists the models your key can use
# edit .env: set LLM_MODEL=<one of them>

python -m codeagent doctor --ping   # checks key, model, Docker, Bandit, LLM connectivity
```

The sandbox image (`python:3.12-slim` + pytest) is built automatically on first run.

## 5. Usage

```bash
# one of the bundled examples
python -m codeagent run --example calc_expression

# your own task
python -m codeagent run "Write a function that validates IPv4 addresses"

# ask for human approval before delivery
python -m codeagent run --example lru_cache --approve

# web UI
streamlit run codeagent/ui/streamlit_app.py
```

Useful flags: `--model`, `--max-attempts N`, `--sandbox docker|subprocess`, `--no-security`, `--secure-prompt`, `--output DIR`. All settings can also be set in `.env` (see `.env.example`).

Each run writes `outputs/<timestamp>_<task>/` containing `solution.py`, `test_solution.py`, `report.md`, `run.json`.

### Demo scenarios

| # | Command | What it shows |
|---|---|---|
| 1 | `run --example palindrome` | passes on the first attempt |
| 2 | `run --example merge_intervals` | tests fail, the agent diagnoses and repairs |
| 3 | `run --example calc_expression` or `password_hashing` | generated code uses `eval` / a weak hash, Bandit blocks it, the agent rewrites it safely |
| 4 | `run --example topological_sort --max-attempts 1` | retry limit reached, clear failure report |
| 5 | `run --example lru_cache --approve` | reject with feedback, the agent revises |

*Screenshots: add them under `docs/` and link them here.*

## 6. Evaluation

A small, honest evidence table instead of a full benchmark: 10 tasks, run once as a **one-shot baseline** (single attempt, no repair loop) and once with the **agent loop**.

```bash
python -m codeagent bench --baseline     # one attempt per task
python -m codeagent bench                # full agent loop
```

Results are written to `outputs/bench_*.md`. Paste them here:

| Mode | Tasks passed |
|---|---|
| One-shot baseline | _fill in_ / 10 |
| Agent loop | _fill in_ / 10 |

_Paste the per-task table from `outputs/bench_agent_*.md` here._ Results depend on the model and vary between runs.

## 7. Project structure

```
codeagent/
  graph.py          LangGraph wiring + the two routing functions
  state.py          AgentState
  models.py         Pydantic models (Spec, ExecResult, Finding, Diagnosis)
  nodes/            analyze/tests/code, verify, diagnose+fix, human_review, report
  llm/              BaseLLM, Groq provider, provider registry, JSON/code extraction
  sandbox/          Runner interface, DockerRunner, SubprocessRunner, Dockerfile
  security/         Scanner interface, Bandit scanner, severity policy
  quality.py        AST checks for generated tests, weakening guard, diffs
  prompts.py        every prompt in one file
  runner.py         streams the graph, handles interrupts
  cli.py            run | bench | models | doctor | examples | graph
  ui/               Streamlit app
examples/tasks.json 10 example tasks
tests/              tests of the agent itself (scripted fake LLM, no API needed)
```

## 8. Extending

- **New LLM provider:** subclass `BaseLLM` (one `_chat` method) and call `register_provider("name", factory)`.
- **New scanner (e.g. Semgrep):** implement `Scanner.scan(code) -> list[Finding]` and add it in `security/__init__.py`.
- **New sandbox backend:** implement `Runner` and add it to `sandbox.BACKENDS`.
- **New node:** write `fn(state, ctx) -> dict`, register it in `nodes/__init__.py`, wire it in `graph.py`.

## 9. Tests of the agent itself

```bash
pip install pytest
python -m pytest -q
```
The suite drives the real graph with a scripted fake LLM and the subprocess backend: first-try pass, self-repair, retry limit, repeated-failure detection, security block and fix, syntax error pre-check, test-weakening rejection, human approve / revise / abort, routing and output parsing.

## 10. Limitations

- Python only, single-file standard-library solutions of function or class size; not whole applications.
- LLM output varies; a weak model may exhaust the attempts. The report always says what happened.
- Generated tests can still encode a wrong interpretation of the task. The spec step states assumptions explicitly, and the human review is the final check.
- Bandit is a heuristic scanner: it misses some issues and can raise false positives.
- With a cloud LLM, task text and generated code are sent to the provider.
- Free-tier API limits apply; the client retries with backoff when rate-limited.

## 11. Future work

Multi-file projects and dependency installation through a pre-approved wheel cache, Semgrep as a second scanner, multiple languages, test-coverage thresholds and mutation testing to measure test strength, spec-clarification questions at intake, CI pipeline, tracing with Langfuse or LangSmith.
