import uuid
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import llm as llm_module, main
from app.auth import User, current_user

TXNS = {
    "TXN-1001": dict(id="TXN-1001", customer_id="c1", amount_cents=5000, currency="USD", merchant="Acme", status="declined",
                     decline_reason="risk", risk_score=90, created_at="2026-01-01", version=1),
    "TXN-1002": dict(id="TXN-1002", customer_id="c2", amount_cents=9000, currency="USD", merchant="Bolt", status="held",
                     decline_reason=None, risk_score=70, created_at="2026-01-02", version=3),
}
DOCS = [dict(id="DOC-holds-1", title="Holds", content="Held payments need risk review.", score=0.9)]


class FakeRepo:
    def __init__(self):
        self.proposals, self.audits = {}, []
        self.snapshots, self.usage = {}, {}

    async def search_docs(self, q, emb, n):
        return DOCS

    async def get_transaction(self, i):
        return TXNS.get(i)

    async def list_transactions(self, status, limit):
        return [t for t in TXNS.values() if status in (None, t["status"])][:limit]

    async def create_proposal(self, action, txn_id, reason, requested_by, expected_txn_version=None, snapshot=None):
        p = dict(id=uuid.uuid4(), action=action, txn_id=txn_id, reason=reason, status="pending", requested_by=requested_by,
                 decided_by=None, result=None, expected_txn_version=expected_txn_version)
        self.proposals[str(p["id"])] = p
        if snapshot is not None:
            sid = uuid.uuid4()
            self.snapshots[str(sid)] = dict(id=sid, proposal_id=p["id"], **snapshot)
        return p

    async def find_snapshot(self, i):
        return next((s for s in self.snapshots.values() if i in (str(s["id"]), str(s["proposal_id"]))), None)

    async def audit_for(self, pid):
        return [dict(id=n, actor=a, event=e, detail=d) for n, (a, e, d) in enumerate(self.audits) if d.get("id") == pid]

    async def policy_version_hash(self):
        return "policy-hash"

    async def tokens_used(self, user_id, day):
        return self.usage.get((user_id, day), (0, 0))[0]

    async def add_usage(self, user_id, day, tokens, cost):
        t, c = self.usage.get((user_id, day), (0, 0))
        self.usage[(user_id, day)] = (t + tokens, c + cost)

    async def list_proposals(self):
        return list(self.proposals.values())

    async def get_proposal(self, pid):
        return self.proposals.get(pid)

    async def decide_proposal(self, pid, status, by):
        p = self.proposals[pid]
        if p["status"] != "pending":
            return None
        p.update(status=status, decided_by=by)
        return dict(p)

    async def finish_proposal(self, pid, status, result):
        self.proposals[pid].update(status=status, result=result)

    async def audit(self, actor, event, detail):
        self.audits.append((actor, event, detail))

    async def list_audit(self):
        return [dict(id=i, actor=a, event=e, detail=d) for i, (a, e, d) in enumerate(self.audits)]


def token(text):
    return "token", text


def call(name, args, id="c1"):
    return "calls", [{"id": id, "name": name, "args": args}]


class FakeLLM:
    """Stands in for app.llm.stream_chat: each scripted round is a list of (kind, value) events."""

    def __init__(self, rounds):
        self.rounds, self.seen = iter(rounds), []

    async def stream_chat(self, messages, tools):
        self.seen.append(messages[:])
        for event in next(self.rounds):
            yield event


@pytest.fixture
def repo():
    return FakeRepo()


@pytest.fixture
def make_client(repo, monkeypatch):
    def make(rounds, role="analyst"):
        fake = FakeLLM(rounds)
        monkeypatch.setattr(llm_module, "stream_chat", fake.stream_chat)
        main.app.state.deps = NS(repo=repo)
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides[current_user] = lambda: User("u1", f"{role}@demo.test", role)
        # approver dependency re-checks via current_user, so the override covers it
        return TestClient(main.app), fake
    yield make
    main.app.dependency_overrides.clear()


def parse_sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        ev, data = block.split("\n")
        out.append((ev.removeprefix("event: "), __import__("json").loads(data.removeprefix("data: "))))
    return out
