"""Docker backend.

Files reach the container as base64 environment variables and a tiny bootstrap (run with
`python -c`) writes them into the tmpfs working directory, then runs pytest. No bind mounts and
no archive copy, so it works identically on native Windows, WSL and Linux, and with a read-only
root filesystem (Docker refuses to copy files into a read-only container).

Isolation per run: no network, read-only root FS, tmpfs working dir, non-root user,
all capabilities dropped, no-new-privileges, memory/CPU/PID limits, hard wall-clock kill.
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

from ..config import Settings
from ..models import ExecResult
from .base import RunnerError
from .parsing import parse_pytest, pytest_args

SANDBOX_DIR = Path(__file__).resolve().parent  # contains the Dockerfile
UID = 1000

# Runs INSIDE the container, in the working directory (/work, a tmpfs).
_BOOT = r"""
import base64, json, os, subprocess, sys
for name, var in (("solution.py", "CA_SOLUTION"), ("test_solution.py", "CA_TESTS")):
    with open(name, "wb") as fh:
        fh.write(base64.b64decode(os.environ.pop(var)))
limit = float(os.environ.pop("CA_TIMEOUT"))
args = json.loads(os.environ.pop("CA_ARGS"))
try:
    sys.exit(subprocess.run([sys.executable] + args, timeout=limit).returncode)
except subprocess.TimeoutExpired:
    print("TIMEOUT: the test run exceeded the sandbox time limit", file=sys.stderr)
    sys.exit(124)
"""


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


class DockerRunner:
    name = "docker"

    def __init__(self, settings: Settings):
        self.s = settings
        try:
            import docker
            from docker.errors import DockerException
        except ImportError as exc:  # pragma: no cover
            raise RunnerError("The 'docker' package is missing: pip install docker") from exc
        self._docker = docker
        self._DockerException = DockerException
        try:
            self.client = docker.from_env()
            self.client.ping()
        except DockerException as exc:
            raise RunnerError(
                "Cannot reach the Docker daemon. Start Docker Desktop (enable WSL integration if "
                "you run inside WSL), or run with --sandbox subprocess for local development only.\n"
                f"Details: {exc}"
            ) from exc

    # ---- setup ---------------------------------------------------------------------------
    def healthcheck(self) -> list[str]:
        try:
            self.ensure_image()
        except RunnerError as exc:
            return [str(exc)]
        return []

    def ensure_image(self) -> None:
        try:
            self.client.images.get(self.s.sandbox_image)
            return
        except self._docker.errors.ImageNotFound:
            pass
        try:
            self.client.images.build(path=str(SANDBOX_DIR), tag=self.s.sandbox_image, rm=True)
        except self._DockerException as exc:
            raise RunnerError(f"Could not build the sandbox image: {exc}") from exc

    # ---- execution -----------------------------------------------------------------------
    def run_tests(self, code: str, tests: str) -> ExecResult:
        self.ensure_image()
        s = self.s
        env = {
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "HOME": "/tmp",
            "CA_SOLUTION": _b64(code), "CA_TESTS": _b64(tests),
            "CA_TIMEOUT": str(s.exec_timeout), "CA_ARGS": json.dumps(pytest_args(s.test_timeout)),
        }
        container = self.client.containers.create(
            s.sandbox_image,
            command=["python", "-c", _BOOT],
            environment=env,
            network_disabled=True,
            read_only=True,
            user=f"{UID}:{UID}",
            working_dir="/work",
            mem_limit=s.memory_limit,
            memswap_limit=s.memory_limit,
            nano_cpus=int(s.cpus * 1e9),
            pids_limit=s.pids_limit,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            tmpfs={
                "/work": "rw,exec,nosuid,size=64m,mode=1777",
                "/tmp": "rw,noexec,nosuid,size=16m,mode=1777",
            },
            log_config=self._docker.types.LogConfig(type="json-file", config={"max-size": "2m", "max-file": "1"}),
            labels={"app": "codeagent-sandbox"},
        )
        start = time.time()
        hard_limit = s.exec_timeout + 15  # the in-container timeout fires first; this is the backstop
        killed = False
        try:
            container.start()
            try:
                exit_code = int(container.wait(timeout=hard_limit).get("StatusCode", 1))
            except Exception as exc:  # wait() raises a requests timeout when the limit passes
                if time.time() - start < hard_limit - 1:
                    raise RunnerError(f"Lost contact with the container: {exc}") from exc
                killed, exit_code = True, 137
                try:
                    container.kill()
                except Exception:  # noqa: BLE001
                    pass
            try:
                container.reload()
                oom = bool(container.attrs.get("State", {}).get("OOMKilled"))
            except Exception:  # noqa: BLE001
                oom = False
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
            timed_out = exit_code == 124 or killed
            if killed:
                stderr += "\nTIMEOUT: the container was killed after the hard time limit"
            if oom:
                stderr += "\nMEMORY LIMIT EXCEEDED: the container was OOM-killed"
            return parse_pytest(stdout, stderr, exit_code, timed_out, self.name, time.time() - start)
        except self._DockerException as exc:
            raise RunnerError(f"Docker execution failed: {exc}") from exc
        finally:
            try:
                container.remove(force=True)
            except Exception:  # noqa: BLE001
                pass
