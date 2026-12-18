from app import payments
from tests.conftest import call, parse_sse, token


def chat(client):
    r = client.post("/api/chat", json={"message": "why TXN-1002 held?"})
    assert r.status_code == 200
    return parse_sse(r.text)


def test_stream_tool_call_and_citations_only_for_retrieved(make_client):
    rounds = [
        [call("get_transaction", '{"id":"TXN-1002"}')],
        [token("Held for risk [TXN-1002] per policy [DOC-holds-1] and [DOC-fake-9].")],
    ]
    client, llm = make_client(rounds)
    evs = chat(client)
    names = [e for e, _ in evs]
    assert names[0] == "tool" and evs[0][1] == {"name": "get_transaction", "args": {"id": "TXN-1002"}}
    assert "token" in names and names[-1] == "done"
    cites = [d["id"] for e, d in evs if e == "citation"]
    assert cites == ["TXN-1002"]  # DOC-holds-1 never retrieved, DOC-fake-9 invented
    tool_msg = [m for m in llm.seen[1] if m["role"] == "tool"][0]
    assert tool_msg["content"].startswith("<data>")  # retrieved text fenced as data


def test_search_docs_citation(make_client):
    rounds = [[call("search_docs", '{"query":"holds"}')], [token("See [DOC-holds-1].")]]
    client, _ = make_client(rounds)
    cites = [d for e, d in chat(client) if e == "citation"]
    assert cites[0]["id"] == "DOC-holds-1" and cites[0]["title"] == "Holds"


def test_propose_action_creates_pending_proposal_and_does_not_execute(make_client, repo, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("agent must not call payments")

    monkeypatch.setattr(payments, "execute", boom)
    rounds = [[call("propose_action", '{"action":"release_hold","txn_id":"TXN-1002","reason":"low risk"}')],
              [token("Proposed.")]]
    client, _ = make_client(rounds)
    evs = chat(client)
    prop = [d for e, d in evs if e == "proposal"][0]
    assert prop["action"] == "release_hold" and prop["txnId"] == "TXN-1002"
    assert repo.proposals[prop["id"]]["status"] == "pending"


def test_propose_unknown_txn_rejected(make_client, repo):
    rounds = [[call("propose_action", '{"action":"refund","txn_id":"TXN-9","reason":"x"}')], [token("no")]]
    client, _ = make_client(rounds)
    assert not [e for e, _ in chat(client) if e == "proposal"] and not repo.proposals


def test_llm_error_becomes_error_event(make_client):
    client, _ = make_client([])  # next() raises StopIteration -> RuntimeError
    evs = chat(client)
    assert [e for e, _ in evs] == ["error", "done"]


def test_proposal_reason_is_stored_masked_but_shown_to_user(make_client, repo):
    reason = "customer jane@example.com confirmed"
    rounds = [[call("propose_action", '{"action":"release_hold","txn_id":"TXN-1002","reason":"%s"}' % reason)],
              [token("Proposed.")]]
    client, _ = make_client(rounds)
    prop = [d for e, d in chat(client) if e == "proposal"][0]
    assert "jane@example.com" not in repo.proposals[prop["id"]]["reason"]
    assert prop["reason"] == reason
