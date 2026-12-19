# CodeAgent

**A Python coding agent that generates a solution, tests it in Docker, scans it with Bandit, and can repair it before human approval.**

Course project: *Advanced AI — Project 9: an agent that analyzes a problem, generates code, runs tests, and proposes corrections.*

## Demo

https://github.com/user-attachments/assets/ed68c3ff-2d4f-4fc0-a774-9e803662198e

## What it does

Give CodeAgent a Python programming task in plain language. It turns the request into a structured specification, generates tests in a separate model call, generates an implementation, and verifies it. If verification fails, it diagnoses the result and can patch the code or tests before trying again. You can optionally review the result, request a revision, or abort. Each run saves the code, tests, and a report.

The project focuses on function- and class-sized Python tasks. It is not intended to generate complete applications or install arbitrary dependencies.

### Objectives

- Turn a natural-language programming request into an explicit, structured specification.
- Generate tests separately from the implementation, then verify the implementation against those tests.
- Use test and security results to guide a bounded repair loop instead of returning unverified code.
- Keep human approval optional and preserve run artifacts so a result can be reviewed.

## Workflow

```mermaid
flowchart TD
    A[Task] --> B[Analyze task into a specification]
    B --> C[Generate pytest tests from the specification]
    C --> D[Generate solution from specification and test names]
    D --> E[Verify: syntax, Bandit, Docker pytest]
    E -->|Pass| F{Approval enabled?}
    F -->|No| H[Write report]
    F -->|Yes| G[Human review]
    E -->|Failure and attempts remain| I[Diagnose failure]
    I --> J[Patch code or tests]
    J --> E
    E -->|Attempt limit reached| H
    G -->|Approve or abort| H
    G -->|Revise with feedback| I
    H --> K[Save artifacts]
```

| Stage | Responsibility |
|---|---|
| `analyze` | Produces a structured specification with entrypoints, requirements, and edge cases. |
| `generate_tests` | Makes a separate LLM call using the specification, then checks the test file’s syntax, imports, test count, and assertions. |
| `generate_code` | Generates the implementation from the specification and test names, not the test bodies. |
| `verify` | Checks syntax, runs Bandit on the solution, and executes pytest in the configured sandbox. |
| `diagnose` / `fix` | Classifies failures; where needed, uses the LLM to identify a root cause and patch either code or tests. Changes are recorded as diffs. |
| `human_review` | Optionally pauses the graph for approval, feedback and revision, or abort. |
| `report` | Saves `solution.py`, `test_solution.py`, `report.md`, and `run.json`. |

The graph is implemented in LangGraph. State transitions and retry/approval routing are defined in `codeagent/graph.py`.

## Technology

- **Orchestration:** LangGraph
- **Model API:** Groq, behind a small provider interface
- **Structured data:** Pydantic
- **Execution:** Docker SDK, pytest, and pytest-timeout
- **Static security analysis:** Bandit
- **Interfaces:** Streamlit and a Rich-based CLI

## Security model and boundaries

Generated code is untrusted. With the default Docker backend, each test run uses a container with network access disabled, a read-only root filesystem, a temporary writable work directory, a non-root user, dropped Linux capabilities, and `no-new-privileges`. The configured defaults include 256 MiB of memory, 1 CPU, a 128-process limit, a 30-second whole-run timeout, and a 10-second per-test timeout. The container is removed after the run. The sandbox image is built automatically on first use. Files are passed to the container without host bind mounts. These controls reduce risk; Docker is not a guarantee against every container escape or host-level issue.

Bandit scans the generated solution on the host; it does not execute the code. HIGH findings block delivery. MEDIUM findings block when confidence is MEDIUM or HIGH. LOW findings are reported but do not block by default. The scan is a heuristic, not a guarantee that code is safe.

The `subprocess` backend is available for development and tests, but it runs code on the host and is **not a security boundary**. Do not use it for untrusted generated code. If Docker is unavailable, the default backend reports an error rather than silently switching to subprocess.

The test-edit guard rejects edits that reduce the number of test functions or assertion constructs. This is a useful safeguard, not proof that a test suite has not been weakened semantically. Generated tests can also reflect an incorrect interpretation of a task; review the specification and results.

## Installation

### Tested environment

The verified setup is **WSL2 with Ubuntu, Docker Desktop integration, and Python 3.14**. Native Windows has not been tested. The package declares Python 3.10 or newer, but the verified environment listed here is the one used for this project’s checks.

You need Docker Desktop running with integration enabled for your WSL distribution, plus a Groq API key. Keep the project in the WSL Linux filesystem (for example, `~/codeagent-project`) rather than under `/mnt/c`.

### Install from the project root

The project root is the directory containing `pyproject.toml`.

```bash
git clone https://github.com/A7mmad2003/codeagent.git
cd codeagent

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[ui]"

cp .env.example .env
```

Edit `.env` and set your own values:

```dotenv
GROQ_API_KEY=your_groq_api_key
LLM_MODEL=your_available_model_id
```

Do not commit `.env` or share its contents. Model availability can change; list models available to your account with:

```bash
python -m codeagent models
```

Then check the local setup and, if desired, test the Groq connection:

```bash
python -m codeagent doctor
python -m codeagent doctor --ping
```

`doctor --ping` makes a real model request. The first run using Docker builds the sandbox image, which can take longer than later runs.

## Usage

Run a bundled example:

```bash
python -m codeagent run --example calc_expression
```

Run a custom task:

```bash
python -m codeagent run "Write a function that validates IPv4 addresses"
```

Request human approval before delivery:

```bash
python -m codeagent run --example lru_cache --approve
```

Launch the Streamlit interface:

```bash
streamlit run codeagent/ui/streamlit_app.py
```

The UI lets you select an available model, choose an example or enter a task, configure the attempt limit and sandbox, and review the generated code, tests, findings, and changes. Model listing requires a working API key. The subprocess option is marked as not isolated.

Useful CLI commands:

```bash
python -m codeagent examples   # list bundled tasks
python -m codeagent graph      # print the workflow as Mermaid
python -m codeagent models     # list chat-capable models for your account
```

The `run` command also accepts options such as `--model`, `--max-attempts`, `--sandbox docker|subprocess`, `--no-security`, `--secure-prompt`, and `--output`. See `python -m codeagent run --help` for the complete options.

Each run writes to `outputs/<timestamp>_<task>/`:

- `solution.py` — generated implementation
- `test_solution.py` — generated pytest suite
- `report.md` — readable run summary, attempts, findings, and diffs
- `run.json` — serialized run state and metadata

## Testing without Groq calls

The project includes automated tests and scripted tools for checks that do not require Groq API calls:

```bash
python -m pytest -q
python scripts/sandbox_check.py
python scripts/dummy_llm.py run --example merge_intervals
python scripts/dummy_llm.py run --example calc_expression --approve
streamlit run scripts/dummy_ui.py
```

The test suite uses a scripted fake LLM for graph behavior. `sandbox_check.py` exercises the Docker sandbox and therefore requires Docker. `dummy_llm.py` and `dummy_ui.py` replay scripted responses without using Groq; the dummy model only supports `merge_intervals` and `calc_expression`.

On the verified WSL2 setup, `python -m pytest -q` completed with **35 passed**. The Docker sandbox check completed with **ALL GOOD**. These checks do not replace testing with a real model, and model output can vary from run to run.

## Project structure

```text
codeagent/
  graph.py              LangGraph construction and routing
  state.py              Shared graph state
  models.py             Pydantic schemas
  nodes/                Generation, verification, repair, review, and reporting
  llm/                  Provider interface, Groq client, model catalog, parsers
  sandbox/              Docker and subprocess runners, pytest output parsing
  security/              Scanner interface, Bandit integration, policy
  ui/                   Streamlit application
  cli.py                Command-line interface
  prompts.py             LLM prompts
  quality.py             Syntax, test-quality, weakening, and diff helpers
examples/tasks.json      Bundled programming tasks
scripts/                 Offline dummy model, probes, and sandbox checks
tests/                   Tests for the agent
```

## Limitations

- Python only; intended for single-file, standard-library programming tasks, not whole applications.
- Results depend on the selected model. A run may need repairs or may reach its configured attempt limit.
- A passing generated test suite does not prove correctness for every interpretation or input.
- Bandit can miss security issues and can report false positives.
- When using Groq, task text and generated code are sent to the model provider.
- WSL2 with Docker Desktop is the tested environment; native Windows has not been verified.
- Dependency ranges are declared in `pyproject.toml`; the project does not include a dependency lockfile.
- No benchmark comparison is reported here. Model behavior and API availability may change.
