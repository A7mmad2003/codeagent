"""Headless UI regression tests. They load the REAL app file (so Streamlit 'magic' applies, exactly
like `streamlit run codeagent/ui/streamlit_app.py`) and swap in the dummy LLM through the registry."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "codeagent" / "ui" / "streamlit_app.py"
SCRIPTS = ROOT / "scripts"
pytestmark = pytest.mark.skipif(not (SCRIPTS / "dummy_llm.py").exists(), reason="scripts/ not installed")


def _labelled(at, kind, label):
    return [w for w in getattr(at, kind) if w.label == label][0]


def _run_to_review(monkeypatch, tmp_path, example):
    sys.path.insert(0, str(SCRIPTS))
    import dummy_llm

    dummy_llm.register()
    for key, value in {"LLM_PROVIDER": "dummy", "LLM_MODEL": "dummy", "OUTPUT_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(key, value)
    at = AppTest.from_file(str(APP), default_timeout=90).run()
    _labelled(at, "selectbox", "Sandbox").select("subprocess").run()
    _labelled(at, "selectbox", "Example task").select(example).run()
    at.button[[b.label for b in at.button].index("Run agent")].click().run()
    return at


@pytest.mark.parametrize("example", ["merge_intervals", "calc_expression"])
def test_pages_render_without_stray_streamlit_objects(monkeypatch, tmp_path, example):
    at = _run_to_review(monkeypatch, tmp_path, example)
    assert not at.exception
    assert not at.get("help_info"), "a DeltaGenerator leaked onto the review page (bare ternary expression)"
    at.button[[b.label for b in at.button].index("Approve")].click().run()
    assert not at.exception
    assert not at.get("help_info"), "a DeltaGenerator leaked onto the result page"
    assert any("PASSED" in s.value for s in at.success)


def test_agent_failure_shows_error_not_a_stuck_spinner(monkeypatch, tmp_path):
    at = _run_to_review(monkeypatch, tmp_path, "merge_intervals")  # known task first, then an unknown one
    at.button[[b.label for b in at.button].index("Reset")].click().run()
    at.text_area[0].set_value("Write a palindrome checker").run()
    at.button[[b.label for b in at.button].index("Run agent")].click().run()
    assert any("dummy model only knows" in e.value for e in at.error)
    assert "Dismiss and start over" in [b.label for b in at.button]
