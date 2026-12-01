"""Minimal Mistral chat-completions client: plain HTTPS, backoff on rate limits, token accounting.

We call the REST endpoint directly with httpx instead of using the SDK. The surface we need is
one endpoint, httpx's MockTransport makes it testable without the network, and it can't be
broken by an SDK version change. Function calling (used by the repair agent) is the same endpoint with a
``tools`` field.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Callable

import httpx
from dotenv import find_dotenv, load_dotenv

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER = 120.0  # never sleep longer than this on a Retry-After header


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.calls += other.calls

    def copy(self) -> "Usage":
        return Usage(self.prompt_tokens, self.completion_tokens, self.calls)

    def minus(self, earlier: "Usage") -> "Usage":
        return Usage(self.prompt_tokens - earlier.prompt_tokens,
                     self.completion_tokens - earlier.completion_tokens,
                     self.calls - earlier.calls)


class MistralClient:
    def __init__(self, api_key: str | None = None, base_url: str = "https://api.mistral.ai/v1",
                 transport: httpx.BaseTransport | None = None, max_retries: int = 6,
                 sleep: Callable[[float], None] = time.sleep):
        if api_key is None:
            load_dotenv(find_dotenv(usecwd=True))
            api_key = os.environ.get("MISTRAL_API_KEY") or None
        if not api_key:
            raise RuntimeError("MISTRAL_API_KEY not set")
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=60.0,
                                  headers={"Authorization": f"Bearer {api_key}"})
        self.max_retries = max_retries
        self._sleep = sleep
        self.usage = Usage()

    def chat(self, messages: list[dict], model: str, tools: list[dict] | None = None,
             temperature: float = 0.0, tool_choice: str | None = None) -> dict:
        """POST /chat/completions and return choices[0].message. Retries 429/5xx with backoff.

        tool_choice: None (server default, "auto"), "any" (must call a tool) or "none".
        """
        body: dict = {"model": model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._http.post("/chat/completions", json=body)
            except httpx.TransportError:  # connection reset, DNS hiccup, read timeout, ...
                if attempt >= self.max_retries:
                    raise
                self._sleep(float(min(2 ** attempt, 30)))
                continue
            if resp.status_code in RETRY_STATUS and attempt < self.max_retries:
                self._sleep(self._delay(resp, attempt))
                continue
            resp.raise_for_status()
            data = resp.json()
            u = data.get("usage") or {}
            self.usage.add(Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0), 1))
            return data["choices"][0]["message"]
        raise AssertionError("unreachable")

    @staticmethod
    def _delay(resp: httpx.Response, attempt: int) -> float:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), MAX_RETRY_AFTER)
            except ValueError:
                pass
        return float(min(2 ** attempt, 30))
