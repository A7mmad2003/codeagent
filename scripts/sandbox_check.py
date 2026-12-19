"""Verify the sandbox guarantees against a REAL Docker daemon. Makes 0 LLM calls.

    python scripts/sandbox_check.py
    python scripts/sandbox_check.py --sandbox subprocess   # only the functional checks run
"""
from __future__ import annotations

import argparse
import sys

from codeagent.config import Settings
from codeagent.sandbox import create_runner
from codeagent.sandbox.base import RunnerError

CASES = [
    # (name, code, tests, predicate(result) -> bool, docker_only)
    ("passing tests are reported as passed",
     "def add(a, b):\n    return a + b\n",
     "from solution import add\n\ndef test_ok():\n    assert add(1, 2) == 3\n",
     lambda r: r.passed and r.passed_count == 1, False),
    ("failing tests are reported with their name",
     "def add(a, b):\n    return a - b\n",
     "from solution import add\n\ndef test_fail():\n    assert add(1, 2) == 3\n",
     lambda r: not r.passed and any("test_fail" in t for t in r.failed_tests), False),
    ("infinite loop is stopped (does not hang)",
     "def spin():\n    while True:\n        pass\n",
     "from solution import spin\n\ndef test_spin():\n    spin()\n",
     lambda r: not r.passed and (r.timed_out or "imeout" in r.combined), False),
    ("a collection error is reported, not crashed",
     "def broken(:\n",
     "from solution import broken\n\ndef test_x():\n    assert broken\n",
     lambda r: not r.passed, False),
    ("NETWORK is blocked",
     "import socket\n\ndef reach():\n    try:\n        socket.create_connection(('1.1.1.1', 53), timeout=3)\n        return 'open'\n    except OSError:\n        return 'blocked'\n",
     "from solution import reach\n\ndef test_net():\n    assert reach() == 'blocked'\n",
     lambda r: r.passed, True),
    ("root filesystem is READ-ONLY",
     "def write_etc():\n    try:\n        open('/etc/codeagent_probe', 'w').write('x')\n        return 'written'\n    except OSError:\n        return 'blocked'\n",
     "from solution import write_etc\n\ndef test_ro():\n    assert write_etc() == 'blocked'\n",
     lambda r: r.passed, True),
    ("/work is writable (tests may use tmp_path)",
     "def write_work():\n    open('/work/ok.txt', 'w').write('x')\n    return True\n",
     "from solution import write_work\n\ndef test_rw():\n    assert write_work()\n",
     lambda r: r.passed, True),
    ("host secrets and files are NOT visible",
     "import os\n\ndef peek():\n    return os.environ.get('GROQ_API_KEY'), sorted(os.listdir('/work'))\n",
     "from solution import peek\n\ndef test_nosecret():\n    key, files = peek()\n    assert key is None\n    assert 'solution.py' in files and '.env' not in files\n",
     lambda r: r.passed, True),
    ("runs as a NON-ROOT user",
     "import os\n\ndef uid():\n    return os.getuid()\n",
     "from solution import uid\n\ndef test_uid():\n    assert uid() == 1000\n",
     lambda r: r.passed, True),
    ("memory limit is enforced (600 MB allocation dies)",
     "def hog():\n    return len(bytearray(600 * 1024 * 1024))\n",
     "from solution import hog\n\ndef test_hog():\n    assert hog() > 0\n",
     lambda r: not r.passed, True),
    ("process limit is enforced (fork-bomb style spawn is capped)",
     "import subprocess\n\ndef spawn():\n    procs = []\n    try:\n        for _ in range(400):\n            procs.append(subprocess.Popen(['sleep', '3']))\n    except OSError:\n        pass\n    n = len(procs)\n    for p in procs:\n        p.kill()\n    return n\n",
     "from solution import spawn\n\ndef test_pids():\n    assert spawn() < 200\n",
     lambda r: r.passed, True),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sandbox", choices=["docker", "subprocess"])
    args = parser.parse_args()
    settings = Settings.from_env(sandbox_backend=args.sandbox, exec_timeout=25, test_timeout=8)
    try:
        runner = create_runner(settings)
    except RunnerError as exc:
        print(f"Cannot start the sandbox: {exc}")
        return 2
    print(f"backend={runner.name}  image={settings.sandbox_image}  (the first run builds the image: be patient)\n")
    failures = 0
    for name, code, tests, predicate, docker_only in CASES:
        if docker_only and runner.name != "docker":
            print(f"  [SKIP] {name}  (needs the docker backend)")
            continue
        try:
            result = runner.run_tests(code, tests)
            ok = predicate(result)
            detail = f"{result.duration_s}s exit={result.exit_code} timed_out={result.timed_out}"
        except Exception as exc:  # noqa: BLE001
            ok, detail, result = False, f"EXCEPTION {exc}", None
        failures += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  ({detail})")
        if not ok and result is not None:
            print("         last output lines: " + " | ".join(result.combined.strip().splitlines()[-4:])[:300])
    if runner.name == "docker":
        left = runner.client.containers.list(all=True, filters={"label": "app=codeagent-sandbox"})
        ok = not left
        failures += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] containers are removed after every run  (leftover: {len(left)})")
    print(f"\n{'ALL GOOD' if not failures else str(failures) + ' CHECK(S) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
