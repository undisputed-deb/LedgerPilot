"""Streaming chat with failover: primary Groq model -> fallback Groq model -> Gemini (only if keyed)."""
import os
from collections.abc import AsyncIterator
from functools import cache
from time import monotonic
from typing import Any

import groq
import httpx
import openai

from .config import env

THRESHOLD = 3  # consecutive transient primary failures that open the breaker
OPEN_SECONDS = 60
TIMEOUT = 30.0
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
ERRORS = (groq.GroqError, openai.OpenAIError, httpx.HTTPError)


class LLMError(Exception):
    pass


class _Breaker:
    # ponytail: per-process state; move to the DB if replicas need to share it
    def __init__(self):
        self.reset()

    def reset(self):
        self.failures, self.open_until = 0, 0.0

    def is_open(self) -> bool:
        return monotonic() < self.open_until

    def fail(self):
        # failures stay >= THRESHOLD after opening, so one failed probe reopens
        self.failures += 1
        if self.failures >= THRESHOLD:
            self.open_until = monotonic() + OPEN_SECONDS


breaker = _Breaker()


@cache
def _client(provider: str) -> Any:
    # max_retries=0: failing over beats retrying the same model
    if provider == "gemini":
        return openai.AsyncOpenAI(api_key=env("GEMINI_API_KEY"), base_url=GEMINI_URL, timeout=TIMEOUT, max_retries=0)
    return groq.AsyncGroq(timeout=TIMEOUT, max_retries=0)


def _chain() -> list[tuple[str, str]]:
    chain = [("groq", env("GROQ_MODEL", "openai/gpt-oss-120b")),
             ("groq", env("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"))]
    if os.environ.get("GEMINI_API_KEY"):
        chain.append(("gemini", env("GEMINI_MODEL", "gemini-2.5-flash")))
    return chain


def _transient(e: Exception) -> bool:
    code = getattr(e, "status_code", None)
    # no status = timeout, dropped connection or in-stream error event
    return code is None or code == 429 or code >= 500


def _reason(e: Exception) -> str:
    code = getattr(e, "status_code", None)
    return f"http_{code}" if code else type(e).__name__


async def _attempt(provider: str, model: str, messages: list, tools: list) -> AsyncIterator[tuple[str, Any]]:
    extra = {"stream_options": {"include_usage": True}} if provider == "gemini" else {}
    stream = await _client(provider).chat.completions.create(
        model=model, messages=messages, stream=True, **({"tools": tools} if tools else {}), **extra
    )
    calls: dict[int, dict] = {}
    usage = None
    started = False
    async for chunk in stream:
        if not started:
            started = True
            yield "model", model
        usage = getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None) or usage
        if not chunk.choices:
            continue
        d = chunk.choices[0].delta
        if d.content:
            yield "token", d.content
        for pos, tc in enumerate(d.tool_calls or []):
            index = pos if tc.index is None else tc.index  # Gemini may omit index
            c = calls.setdefault(index, {"id": "", "name": "", "args": ""})
            c["id"] = tc.id or c["id"]
            if tc.function:
                c["name"] += tc.function.name or ""
                c["args"] += tc.function.arguments or ""
    if usage:
        yield "usage", {"input": usage.prompt_tokens, "output": usage.completion_tokens}
    yield "calls", [calls[i] for i in sorted(calls)]


async def stream_chat(messages: list, tools: list) -> AsyncIterator[tuple[str, Any]]:
    """Events: model, token, usage, calls, failover. See RESULT_llm.md."""
    chain = _chain()
    failed: dict | None = None  # pending failover event, sent once the next model is known
    for i, (provider, model) in enumerate(chain):
        primary = i == 0
        if primary and breaker.is_open():
            failed = {"from": model, "reason": "circuit_open"}
            continue
        if failed:
            yield "failover", {**failed, "to": model}
        emitted = False
        try:
            if primary and os.environ.get("LLM_SIMULATE_GROQ_FAILURE") == "1":
                raise groq.GroqError("simulated failure")
            async for kind, val in _attempt(provider, model, messages, tools):
                emitted = emitted or kind == "token"
                yield kind, val
        except ERRORS as e:
            if primary and _transient(e):
                breaker.fail()
            failed = {"from": model, "reason": _reason(e), **({"reset": True} if emitted else {})}
            continue
        if primary:
            breaker.reset()
        return
    raise LLMError(f"all models failed: {failed['reason'] if failed else 'none configured'}")
