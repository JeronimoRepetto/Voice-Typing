"""Minimal OpenAI-compatible chat client (LM Studio) over stdlib ``urllib``.

Raises on any HTTP, network, timeout or shape error; the caller falls back to the raw
transcript. Every request carries LM Studio's ``ttl`` so a just-in-time loaded model
unloads itself after ``ttl_s`` idle seconds (each request resets the timer). Thinking
output is disabled where the server honours it and stripped by
``core.correction.strip_reply`` regardless.
"""

from __future__ import annotations

import json
import urllib.request

from voice_typing.core.config import LlmConfig

Messages = list[dict[str, str]]

# Cheapest request that makes LM Studio load the model (JIT) with our TTL.
WARMUP_MESSAGES: Messages = [{"role": "user", "content": "hi"}]


def build_payload(model: str, messages: Messages, *, max_tokens: int, ttl_s: int) -> dict:
    body: dict = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
        # Qwen 3.x chat templates read this; servers that do not know it ignore it.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if ttl_s > 0:
        body["ttl"] = ttl_s
    return body


class LlmClient:
    def __init__(self, cfg: LlmConfig) -> None:
        self._url = cfg.base_url.rstrip("/") + "/chat/completions"
        self._model = cfg.model
        self._timeout = cfg.timeout_s
        self._load_timeout = max(cfg.timeout_s, cfg.load_timeout_s)
        self._max_tokens = cfg.max_tokens
        self._ttl = cfg.ttl_s

    def complete(self, messages: Messages, timeout: float | None = None) -> str:
        body = build_payload(self._model, messages, max_tokens=self._max_tokens, ttl_s=self._ttl)
        return self._post(body, self._timeout if timeout is None else timeout)

    def warm_up(self) -> None:
        """Trigger a just-in-time load (and reset the TTL) with a one-token request."""
        body = build_payload(self._model, WARMUP_MESSAGES, max_tokens=1, ttl_s=self._ttl)
        self._post(body, self._load_timeout)

    def _post(self, body: dict, timeout: float) -> str:
        request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"].get("content")
        if not isinstance(content, str):
            raise ValueError("LLM reply has no text content")
        return content
