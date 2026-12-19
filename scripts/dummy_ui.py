"""Run the Streamlit UI with the dummy LLM (no API calls):  streamlit run scripts/dummy_ui.py"""
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["LLM_PROVIDER"] = "dummy"
os.environ["LLM_MODEL"] = "dummy"

import dummy_llm  # noqa: E402

dummy_llm.register()
runpy.run_path(str(HERE.parent / "codeagent" / "ui" / "streamlit_app.py"), run_name="__main__")
