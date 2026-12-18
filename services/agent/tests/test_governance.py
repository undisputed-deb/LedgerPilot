import asyncio

import httpx
import pytest

from app import governance, payments
from tests.conftest import call, parse_sse, token

EMAIL = "jane.doe@example.com"


def chat(client, message="why TXN-1002 held?"):
    r = client.post("/api/chat", json={"message": message})
    assert r.status_code == 200
    return parse_sse(r.text)


def propose(reason="low risk"):
    return [[call("propose_action", '{"action":"release_hold","txn_id":"TXN-1002","reason":"%s"}' % reason)],
            [("model", "m-1"), token("Proposed.")]]


def test_pii_redacted_for_llm_and_audit_but_restored_for_user(make_client, repo):
    rounds = [[call("search_docs", '{"query":"<EMAIL_1>"}')], [token("Mail <EMA"), token("IL_1> now")]]
    client, llm = make_client(rounds)
    evs = chat(client, f"customer {EMAIL} asks")
    assert EMAIL not in str(llm.seen) and EMAIL not in str(repo.audits)
    assert "".join(d["text"] for e, d in evs if e == "token") == f"Mail {EMAIL} now"
    assert [d for e, d in evs if e == "tool"][0]["args"] == {"query": EMAIL}


def test_tool_output_redacted(make_client, repo, monkeypatch):
    async def docs(*a):
        return [{"id": "DOC-holds-1", "title": "Holds", "content": f"contact {EMAIL}"}]

    monkeypatch.setattr(repo, "search_docs", docs)
    client, llm = make_client([[call("search_docs", '{"query":"holds"}')], [token("ok")]])
    chat(client)
    assert EMAIL not in str(llm.seen)


def test_failover_event_and_reset_drops_partial_answer(make_client):
    rounds = [[token("half [TXN-1002]"), ("failover", {"from": "a", "to": "b", "reason": "429", "reset": True}), token("full")]]
    client, _ = make_client(rounds)
    evs = chat(client)
    assert ("failover", {"from": "a", "to": "b", "reason": "429", "reset": True}) in evs
    assert not [e for e, _ in evs if e == "citation"]


def test_proposal_stores_version_and_snapshot_and_replay(make_client, repo):
    client, _ = make_client(propose(f"asked by {EMAIL}"))
    prop = [d for e, d in chat(client, f"release for {EMAIL}") if e == "proposal"][0]
    assert repo.proposals[prop["id"]]["expected_txn_version"] == 3
    [snap] = repo.snapshots.values()
    assert snap["user_id"] == "u1" and snap["policy_version_hash"] == "policy-hash" and len(snap["prompt_hash"]) == 64
    assert snap["guardrails_passed"]["risk_rule_passed"] is True and EMAIL not in str(snap)
    client, _ = make_client([], role="approver")
    for key in (prop["id"], str(snap["id"])):
        body = client.get(f"/decisions/{key}/replay").json()
        assert body["proposal"]["id"] == prop["id"] and body["snapshot"]["userId"] == "u1"
        assert [a["event"] for a in body["audit"]] == ["proposal_created"]
    assert client.get("/decisions/nope/replay").status_code == 404
    client, _ = make_client([], role="analyst")
    assert client.get(f"/decisions/{prop['id']}/replay").status_code == 403


def test_stale_proposal_fails_with_409_body(make_client, repo, monkeypatch):
    seen = {}

    async def stale(action, txn, key, client=None, expected_version=None):
        seen["v"] = expected_version
        raise payments.StaleProposal()

    monkeypatch.setattr(payments, "execute", stale)
    client, _ = make_client(propose())
    prop = [d for e, d in chat(client) if e == "proposal"][0]
    client, _ = make_client([], role="approver")
    r = client.post(f"/api/proposals/{prop['id']}/approve")
    assert r.status_code == 409 and r.json() == payments.STALE_BODY and seen["v"] == 3
    assert repo.proposals[prop["id"]]["status"] == "failed"


def test_payments_sends_expected_version_and_detects_stale(monkeypatch):
    monkeypatch.setenv("PAYMENTS_SERVICE_TOKEN", "t")

    def handler(req):
        assert req.headers["X-Expected-Version"] == "3"
        return httpx.Response(409, json=payments.STALE_BODY)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await payments.execute("refund", "TXN-1", "k", client=c, expected_version=3)

    with pytest.raises(payments.StaleProposal):
        asyncio.run(run())


def test_usage_recorded_and_budget_exhausted_429(make_client, repo, monkeypatch):
    monkeypatch.setenv("DAILY_TOKEN_BUDGET", "100")
    client, _ = make_client([[token("hi"), ("usage", {"input": 60, "output": 40})]])
    chat(client)
    [(tokens, cost)] = repo.usage.values()
    assert tokens == 100 and cost > 0
    r = client.post("/api/chat", json={"message": "again"})
    assert r.status_code == 429 and 0 < int(r.headers["Retry-After"]) <= 86400


def test_cost_rates_configurable(monkeypatch):
    monkeypatch.setenv("LLM_INPUT_COST_PER_MILLION", "1")
    monkeypatch.setenv("LLM_OUTPUT_COST_PER_MILLION", "2")
    assert governance.cost_usd(1_000_000, 500_000) == 2.0
