from migrator.translate import SYSTEM_PROMPT, extract_code, retry, translate


class FakeClient:
    def __init__(self, reply):
        self.reply, self.messages = reply, []

    def chat(self, messages, model, tools=None, temperature=0.0):
        self.messages.append(messages)
        return {"role": "assistant", "content": self.reply}


def test_extract_first_python_block():
    assert extract_code("Here:\n```python\nx = 1\n```\nand\n```python\ny=2\n```") == "x = 1"


def test_extract_plain_fence():
    assert extract_code("```\nx = 1\n```") == "x = 1"


def test_extract_no_fence():
    assert extract_code("x = 1\n") == "x = 1"


def test_extract_unclosed_fence():
    assert extract_code("```python\nx = 1\n") == "x = 1"


def test_system_prompt_rules():
    for rule in ["0-based", "column-major", "_m", "numpy", "order='F'"]:
        assert rule in SYSTEM_PROMPT


def test_translate_sends_matlab_and_returns_code():
    fc = FakeClient("```python\nx = 1\n```")
    out = translate("x = 1;", fc)
    assert out == "x = 1"
    msgs = fc.messages[0]
    assert msgs[0]["role"] == "system" and msgs[0]["content"] == SYSTEM_PROMPT
    assert "x = 1;" in msgs[-1]["content"]


def test_retry_includes_previous_python_and_feedback():
    fc = FakeClient("```python\ny = 2\n```")
    out = retry("y = 2;", "y = 3", "y: value mismatch", fc)
    assert out == "y = 2"
    content = fc.messages[0][-1]["content"]
    assert "y = 2;" in content and "y = 3" in content and "y: value mismatch" in content


def test_system_prompt_loop_rule():
    assert "range(1, n + 1)" in SYSTEM_PROMPT


def test_system_prompt_states_library_versions():
    import numpy
    import scipy
    assert f"NumPy {numpy.__version__}" in SYSTEM_PROMPT and f"SciPy {scipy.__version__}" in SYSTEM_PROMPT
    assert "np.trapezoid" in SYSTEM_PROMPT
