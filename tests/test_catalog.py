from codeagent.llm.catalog import is_chat_model, rank_models
from codeagent.models import ExecResult
from codeagent.nodes.repair import _classify

IDS = ["allam-2-7b", "whisper-large-v3", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
       "openai/gpt-oss-safeguard-20b", "qwen/qwen3.8-27b", "canopylabs/orpheus-v1-english",
       "meta-llama/llama-prompt-guard-2-86m", "mystery-model"]


def test_non_chat_models_are_hidden_and_sizes_sorted():
    assert rank_models(IDS) == ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b",
                                "allam-2-7b", "mystery-model"]
    assert len(rank_models(IDS, include_all=True)) == len(IDS)
    assert not is_chat_model("whisper-large-v3") and is_chat_model("openai/gpt-oss-20b")


def test_handled_indentation_error_is_not_a_syntax_failure():
    out = ("E   IndentationError: unexpected indent\n\nThe above exception was the direct cause\n"
           "E   ValueError: invalid expression\n1 failed, 11 passed in 0.05s")
    result = ExecResult(passed=False, exit_code=1, stdout=out, passed_count=11, failed_count=1)
    assert _classify(result, None, [], "") == "runtime"


def test_real_collection_syntax_error_is_still_syntax():
    out = "ERROR collecting test_solution.py\nE     File solution.py, line 1\nE   SyntaxError: invalid syntax\n"
    assert _classify(ExecResult(passed=False, exit_code=2, stdout=out), None, [], "") == "syntax"
