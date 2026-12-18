from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from app import llm

PRIMARY, FALLBACK = "openai/gpt-oss-120b", "openai/gpt-oss-20b"
REQ = httpx.Request("POST", "http://test")


def status_error(code):
    return groq.APIStatusError("boom", response=httpx.Response(code, request=REQ), body=None)


def chunk(content=None, tool_calls=None, usage=None):
    delta = NS(content=content, tool_calls=tool_calls)
    return NS(choices=[NS(delta=delta)], usage=None, x_groq=NS(usage=usage) if usage else None)


def tc(index, id=None, name=None, args=None):
    return NS(index=index, id=id, function=NS(name=name, arguments=args))


class Fake:
    """script maps model -> list of chunks/exceptions; an exception is raised when reached."""

    def __init__(self, script):
        self.script, self.seen = script, []
        self.chat = NS(completions=NS(create=self.create))

    async def create(self, model, **kw):
        self.seen.append(model)
        items = self.script[model]

        async def gen():
            for item in items:
                if isinstance(item, Exception):
                    raise item
                yield item

        return gen()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("GROQ_MODEL", "GROQ_FALLBACK_MODEL", "GEMINI_API_KEY", "GEMINI_MODEL", "LLM_SIMULATE_GROQ_FAILURE"):
        monkeypatch.delenv(k, raising=False)
    llm.breaker.reset()


def use(monkeypatch, script):
    fake = Fake(script)
    monkeypatch.setattr(llm, "_client", lambda provider: fake)
    return fake


async def run():
    return [e async for e in llm.stream_chat([{"role": "user", "content": "hi"}], [])]


async def test_primary_success_tokens_calls_usage(monkeypatch):
    use(monkeypatch, {PRIMARY: [
        chunk("Hel"), chunk("lo"),
        chunk(tool_calls=[tc(0, "c1", "search_", '{"query":')]),
        chunk(tool_calls=[tc(0, name="docs", args='"x"}')]),
        chunk(usage=NS(prompt_tokens=7, completion_tokens=3)),
    ]})
    assert await run() == [
        ("model", PRIMARY), ("token", "Hel"), ("token", "lo"),
        ("usage", {"input": 7, "output": 3}),
        ("calls", [{"id": "c1", "name": "search_docs", "args": '{"query":"x"}'}]),
    ]


@pytest.mark.parametrize("err", [status_error(429), status_error(503), groq.APITimeoutError(REQ),
                                 httpx.ReadError("cut"), status_error(400)])
async def test_failover_to_fallback(monkeypatch, err):
    use(monkeypatch, {PRIMARY: [err], FALLBACK: [chunk("ok")]})
    ev = await run()
    assert ev[0][0] == "failover" and ev[0][1]["from"] == PRIMARY and ev[0][1]["to"] == FALLBACK
    assert "reset" not in ev[0][1] and ev[0][1]["reason"]
    assert ev[1:3] == [("model", FALLBACK), ("token", "ok")]


async def test_mid_stream_death_sets_reset(monkeypatch):
    use(monkeypatch, {PRIMARY: [chunk("par"), status_error(500)], FALLBACK: [chunk("full")]})
    ev = await run()
    assert ev[2][0] == "failover" and ev[2][1]["reset"] is True
    assert ev[3:5] == [("model", FALLBACK), ("token", "full")]


async def test_all_fail_raises(monkeypatch):
    use(monkeypatch, {PRIMARY: [status_error(500)], FALLBACK: [status_error(500)]})
    with pytest.raises(llm.LLMError):
        await run()


async def test_breaker_opens_then_half_opens(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(llm, "monotonic", lambda: now[0])
    fake = use(monkeypatch, {PRIMARY: [status_error(429)], FALLBACK: [chunk("ok")]})
    for _ in range(llm.THRESHOLD):
        await run()
    fake.seen.clear()
    ev = await run()
    assert fake.seen == [FALLBACK] and ev[0][1]["reason"] == "circuit_open"
    now[0] += llm.OPEN_SECONDS + 1
    fake.seen.clear()
    await run()  # one probe, fails, reopens
    await run()
    assert fake.seen == [PRIMARY, FALLBACK, FALLBACK]


async def test_success_and_client_errors_do_not_open_breaker(monkeypatch):
    fake = use(monkeypatch, {PRIMARY: [status_error(400)], FALLBACK: [chunk("ok")]})
    for _ in range(llm.THRESHOLD + 1):
        await run()
    assert fake.seen[-2] == PRIMARY
    fake.script[PRIMARY] = [status_error(500)]
    await run()
    await run()
    fake.script[PRIMARY] = [chunk("ok")]
    await run()  # success resets the count
    fake.script[PRIMARY] = [status_error(500)]
    await run()
    fake.seen.clear()
    await run()
    assert fake.seen == [PRIMARY, FALLBACK]


async def test_simulated_primary_failure(monkeypatch):
    monkeypatch.setenv("LLM_SIMULATE_GROQ_FAILURE", "1")
    fake = use(monkeypatch, {FALLBACK: [chunk("ok")]})
    ev = await run()
    assert fake.seen == [FALLBACK] and ev[0][0] == "failover"


async def test_gemini_only_with_key(monkeypatch):
    assert [m for _, m in llm._chain()] == [PRIMARY, FALLBACK]
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_MODEL", "g-test")
    fake = use(monkeypatch, {PRIMARY: [status_error(500)], FALLBACK: [status_error(500)], "g-test": [chunk("ok")]})
    ev = await run()
    assert fake.seen == [PRIMARY, FALLBACK, "g-test"] and ("model", "g-test") in ev
