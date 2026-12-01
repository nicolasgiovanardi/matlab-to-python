import json

import httpx
import pytest

from migrator.llm import MistralClient

OK_BODY = {
    "choices": [{"message": {"role": "assistant", "content": "hi"}}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 2},
}


def client_with(handler, **kw):
    return MistralClient(api_key="k", transport=httpx.MockTransport(handler), **kw)


def test_chat_returns_message_and_counts_usage():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json=OK_BODY)

    c = client_with(handler)
    msg = c.chat([{"role": "user", "content": "x"}], model="codestral-latest")
    assert msg["content"] == "hi"
    assert c.usage.prompt_tokens == 5 and c.usage.completion_tokens == 2 and c.usage.calls == 1
    assert seen["auth"] == "Bearer k" and seen["body"]["model"] == "codestral-latest"
    assert "tools" not in seen["body"]


def test_chat_retries_429_then_succeeds():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        return httpx.Response(429) if len(calls) <= 2 else httpx.Response(200, json=OK_BODY)

    c = client_with(handler, sleep=sleeps.append)
    assert c.chat([{"role": "user", "content": "x"}], model="m")["content"] == "hi"
    assert len(sleeps) == 2 and sleeps[0] < sleeps[1]


def test_chat_honours_retry_after():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json=OK_BODY)

    client_with(handler, sleep=sleeps.append).chat([{"role": "user", "content": "x"}], model="m")
    assert sleeps == [7.0]


def test_chat_gives_up_after_max_retries():
    c = client_with(lambda req: httpx.Response(429), max_retries=2, sleep=lambda s: None)
    with pytest.raises(httpx.HTTPStatusError):
        c.chat([{"role": "user", "content": "x"}], model="m")


def test_chat_does_not_retry_400():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(400, json={"message": "bad model"})

    with pytest.raises(httpx.HTTPStatusError):
        client_with(handler, sleep=lambda s: None).chat([{"role": "user", "content": "x"}], model="m")
    assert len(calls) == 1


def test_missing_key(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="MISTRAL_API_KEY not set"):
        MistralClient()


def test_key_read_from_dotenv_in_cwd(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("MISTRAL_API_KEY=from-file\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MISTRAL_API_KEY", "placeholder")  # so monkeypatch restores the env afterwards
    monkeypatch.delenv("MISTRAL_API_KEY")
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        return httpx.Response(200, json=OK_BODY)

    MistralClient(transport=httpx.MockTransport(handler)).chat([{"role": "user", "content": "x"}], model="m")
    assert seen["auth"] == "Bearer from-file"


def test_chat_retries_transport_errors():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("network down")
        return httpx.Response(200, json=OK_BODY)

    assert client_with(handler, sleep=sleeps.append).chat([{"role": "user", "content": "x"}], model="m")["content"] == "hi"
    assert len(sleeps) == 1


def test_tool_choice_sent_only_when_given():
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json=OK_BODY)

    c = client_with(handler)
    tools = [{"type": "function", "function": {"name": "f", "parameters": {"type": "object", "properties": {}}}}]
    c.chat([{"role": "user", "content": "x"}], model="m", tools=tools)
    c.chat([{"role": "user", "content": "x"}], model="m", tools=tools, tool_choice="any")
    assert "tool_choice" not in bodies[0] and bodies[1]["tool_choice"] == "any"
