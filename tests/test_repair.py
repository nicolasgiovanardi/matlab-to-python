import json

import pytest

from migrator.llm import Usage
from migrator.repair import TOOLS, RepairContext, repair, run_tool
from migrator.verify import prepare_reference, verify_python

pytestmark = pytest.mark.octave

MATLAB = "x = [1 2 3];\ny = cumsum(x);\nz = sum(y);"
BUGGY = "import numpy as np\nx = np.array([1, 2, 3])\ny = np.cumsum(x) - 1\nz = y.sum()\n"
FIXED = "import numpy as np\nx = np.array([1, 2, 3])\ny = np.cumsum(x)\nz = y.sum()\n"


def make_ctx(python_src=BUGGY, history=None):
    ref = prepare_reference(MATLAB)
    v = verify_python(ref, python_src)
    fb = v.checkpoints.summary(MATLAB)
    return RepairContext(MATLAB, python_src, fb, ref, v, history or [])


def call(_tool, _id="c1", **args):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"id": _id, "type": "function",
                            "function": {"name": _tool, "arguments": json.dumps(args)}}]}


class ToolClient:
    def __init__(self, replies):
        self.replies, self.requests, self.usage = list(replies), [], Usage()

    def chat(self, messages, model, tools=None, temperature=0.0, tool_choice=None):
        self.requests.append({"messages": [dict(m) for m in messages], "tools": tools, "tool_choice": tool_choice})
        self.usage.add(Usage(10, 5, 1))
        return self.replies.pop(0) if self.replies else {"role": "assistant", "content": "I give up."}


def tool_results(client, i):
    return [m for m in client.requests[i]["messages"] if m["role"] == "tool"]


def test_tool_schemas_named_as_spec():
    names = {t["function"]["name"] for t in TOOLS}
    assert names == {"get_divergence", "get_expected_value", "read_matlab", "read_python",
                     "run_python_snippet", "submit_fix"}


def test_happy_path_divergence_snippet_submit():
    fc = ToolClient([call("get_divergence"),
                     call("run_python_snippet", code="print(y)", prelude_lines=3),
                     call("submit_fix", diagnosis="spurious -1 after cumsum", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    assert out.python_src == FIXED and out.diagnosis == "spurious -1 after cumsum" and out.tool_calls == 3
    assert "First divergence" in tool_results(fc, 1)[0]["content"]
    assert "[0 2 5]" in tool_results(fc, 2)[-1]["content"]          # prelude ran the program's first 3 lines
    assert [t["tool"] for t in out.trace] == ["get_divergence", "run_python_snippet", "submit_fix"]


def test_get_expected_value():
    r = run_tool("get_expected_value", {"name": "y"}, make_ctx())
    assert "1" in r and "3" in r and "6" in r
    assert "no checkpoint" in run_tool("get_expected_value", {"name": "nope"}, make_ctx()).lower()


def test_read_tools_number_lines():
    ctx = make_ctx()
    assert run_tool("read_matlab", {"start": 2, "end": 2}, ctx).strip() == "2: y = cumsum(x);"
    assert run_tool("read_python", {"start": 3, "end": 3}, ctx).strip() == "3: y = np.cumsum(x) - 1"


def test_snippet_timeout_reported():
    assert "timed out" in run_tool("run_python_snippet", {"code": "while True: pass"}, make_ctx(), timeout=1).lower()


def test_tool_result_truncated():
    r = run_tool("run_python_snippet", {"code": "print('a' * 10000)"}, make_ctx())
    assert len(r) <= 3000


def test_budget_forces_submit():
    fc = ToolClient([call("read_python", start=1, end=4)] * 7 +
                    [call("submit_fix", diagnosis="d", python_source=FIXED)])
    out = repair(make_ctx(), fc, max_tool_calls=8)
    last = fc.requests[-1]
    assert last["tool_choice"] == "any" and [t["function"]["name"] for t in last["tools"]] == ["submit_fix"]
    assert out.python_src == FIXED and len(fc.requests) == 8


def test_never_submits_returns_none():
    fc = ToolClient([call("read_python", start=1, end=4)] * 20)
    out = repair(make_ctx(), fc, max_tool_calls=8)
    assert out.python_src is None and len(fc.requests) == 8


def test_bad_arguments_and_unknown_tool_are_reported_back():
    bad_json = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "a", "type": "function", "function": {"name": "read_python", "arguments": "{not json"}}]}
    fc = ToolClient([bad_json, call("frobnicate"), call("read_matlab"),
                     call("submit_fix", diagnosis="d", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    errs = [tool_results(fc, i)[-1]["content"] for i in (1, 2, 3)]
    assert "invalid" in errs[0].lower() and "unknown tool" in errs[1].lower() and "error" in errs[2].lower()
    assert out.python_src == FIXED


def test_text_reply_with_code_block_is_accepted():
    fc = ToolClient([{"role": "assistant", "content": f"The -1 is wrong.\n```python\n{FIXED}```"}])
    out = repair(make_ctx(), fc)
    assert out.python_src.strip() == FIXED.strip() and "The -1 is wrong." in out.diagnosis


def test_history_in_first_message():
    fc = ToolClient([call("submit_fix", diagnosis="d", python_source=FIXED)])
    repair(make_ctx(history=["round 2: tried changing x"]), fc)
    first_user = next(m for m in fc.requests[0]["messages"] if m["role"] == "user")["content"]
    assert "tried changing x" in first_user and "y = cumsum(x);" in first_user


def test_empty_submission_rejected_then_resubmitted():
    fc = ToolClient([call("submit_fix", diagnosis="d", python_source="  "),
                     call("submit_fix", diagnosis="d", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    assert out.python_src == FIXED and "empty" in tool_results(fc, 1)[-1]["content"].lower()


def test_on_tool_callback():
    seen = []
    fc = ToolClient([call("get_divergence"), call("submit_fix", diagnosis="d", python_source=FIXED)])
    repair(make_ctx(), fc, on_tool=seen.append)
    assert [s["tool"] for s in seen] == ["get_divergence", "submit_fix"]


WRONG = BUGGY.replace("- 1", "- 2")


def test_submit_fix_checks_and_returns_new_divergence():
    fc = ToolClient([call("submit_fix", diagnosis="try -2", python_source=WRONG),
                     call("submit_fix", diagnosis="remove the -1", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    feedback = tool_results(fc, 1)[-1]["content"]
    assert "not equivalent" in feedback.lower() and "First divergence" in feedback
    assert out.python_src == FIXED and out.diagnosis == "remove the -1"


def test_unimproved_submission_is_not_returned():
    fc = ToolClient([call("submit_fix", diagnosis="try -2", python_source=WRONG)] * 8)
    out = repair(make_ctx(), fc, max_tool_calls=8)
    assert out.python_src is None and len(fc.requests) == 8 and "try -2" in out.attempted


def test_duplicate_submission_is_called_out():
    fc = ToolClient([call("submit_fix", diagnosis="a", python_source=WRONG),
                     call("submit_fix", diagnosis="a", python_source=WRONG),
                     call("submit_fix", diagnosis="b", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    assert "already submitted" in tool_results(fc, 2)[-1]["content"].lower() and out.python_src == FIXED


def test_default_repair_model_is_mistral_large():
    from migrator.repair import REPAIR_MODEL
    assert REPAIR_MODEL == "mistral-large-latest"


# --- Phase 2b review fixes
def multi(*calls_):
    return {"role": "assistant", "content": "", "tool_calls": [c["tool_calls"][0] | {"id": f"m{i}"}
                                                               for i, c in enumerate(calls_)]}


def test_review_1_tool_calls_capped_within_one_reply():
    fc = ToolClient([multi(*[call("read_python", start=1, end=2)] * 20)])
    out = repair(make_ctx(), fc, max_tool_calls=8)
    results = tool_results(fc, 1) if len(fc.requests) > 1 else []
    assert out.tool_calls <= 8
    executed = [t for t in out.trace if not t["result_preview"].startswith("Not executed")]
    assert len(executed) <= 8


def test_review_2_hardcoded_expected_values_rejected():
    hard = "import numpy as np\nx = np.array([1, 2, 3])\ny = np.array([1.0, 3.0, 6.0])\nz = y.sum()\n"
    fc = ToolClient([call("get_expected_value", name="y"),
                     call("submit_fix", diagnosis="paste", python_source=hard),
                     call("submit_fix", diagnosis="real fix", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    assert "hardcode" in tool_results(fc, 2)[-1]["content"].lower()
    assert out.python_src == FIXED


def test_review_2_prompt_forbids_hardcoding():
    from migrator.repair import SYSTEM
    assert "hardcode" in SYSTEM.lower()


def test_review_3_tools_follow_latest_submission():
    fc = ToolClient([call("submit_fix", diagnosis="a", python_source=WRONG + "# NEW\n"),
                     call("read_python", start=5, end=5), call("get_divergence"),
                     call("submit_fix", diagnosis="b", python_source=FIXED)])
    repair(make_ctx(), fc)
    assert "# NEW" in tool_results(fc, 2)[-1]["content"]
    assert "Not equivalent" not in tool_results(fc, 3)[-1]["content"]   # get_divergence = plain report
    assert "y" in tool_results(fc, 3)[-1]["content"]


def test_review_4_original_program_is_the_baseline():
    worse = "x = 0\ny = 0\nz = 0\n"
    fc = ToolClient([call("submit_fix", diagnosis="worse", python_source=worse)] * 8)
    assert repair(make_ctx(), fc).python_src is None


def test_review_5_api_error_keeps_round_best():
    better = "import numpy as np\nx = np.array([1, 2, 3])\ny = np.cumsum(x)\nz = 0\n"

    class Failing(ToolClient):
        def chat(self, *a, **k):
            if len(self.requests) >= 1:
                raise RuntimeError("429 exhausted")
            return super().chat(*a, **k)

    out = repair(make_ctx(), Failing([call("submit_fix", diagnosis="better", python_source=better)]))
    assert out.api_error == "429 exhausted" and out.python_src == better


def test_review_6_empty_reply_not_sent_back_as_empty_assistant_message():
    fc = ToolClient([{"role": "assistant", "content": ""},
                     call("submit_fix", diagnosis="d", python_source=FIXED)])
    repair(make_ctx(), fc)
    assert not any(m["role"] == "assistant" and not m.get("content") and not m.get("tool_calls")
                   for m in fc.requests[1]["messages"])


def test_review_malformed_function_field_is_error_text():
    bad = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "a", "type": "function", "function": None},
        {"id": "b", "type": "function", "function": {"name": "read_python", "arguments": 5}}]}
    fc = ToolClient([bad, call("submit_fix", diagnosis="d", python_source=FIXED)])
    out = repair(make_ctx(), fc)
    assert out.python_src == FIXED and all("error" in m["content"].lower() or "unknown" in m["content"].lower()
                                           for m in tool_results(fc, 1))


def test_parallel_reads_still_leave_a_forced_submit():
    # Seen live: one reply with 11 parallel get_expected_value calls used the whole budget and the
    # round ended without the agent ever being asked to submit.
    fc = ToolClient([multi(*[call("get_expected_value", name="y")] * 11),
                     call("submit_fix", diagnosis="d", python_source=FIXED)])
    out = repair(make_ctx(), fc, max_tool_calls=8)
    assert len(fc.requests) == 2
    assert fc.requests[1]["tool_choice"] == "any"
    assert [t["function"]["name"] for t in fc.requests[1]["tools"]] == ["submit_fix"]
    assert out.python_src == FIXED and out.tool_calls <= 8


def test_reading_only_for_half_the_budget_gets_a_nudge_to_test():
    fc = ToolClient([call("get_expected_value", name="y")] * 4 +
                    [call("submit_fix", diagnosis="d", python_source=FIXED)])
    repair(make_ctx(), fc, max_tool_calls=8)
    users = [m["content"] for m in fc.requests[4]["messages"] if m["role"] == "user"]
    assert any("run_python_snippet" in u and "submit_fix" in u for u in users[1:])
    earlier = [m["content"] for m in fc.requests[3]["messages"] if m["role"] == "user"]
    assert len(earlier) == 1    # no nudge before half the budget


def test_unexecuted_calls_are_not_reported_to_the_page():
    seen = []
    fc = ToolClient([multi(*[call("get_expected_value", name="y")] * 11)])
    repair(make_ctx(), fc, max_tool_calls=8, on_tool=seen.append)
    assert seen and all(e["args"] is not None for e in seen)
