from app import payments


def seed(repo):
    import asyncio
    return asyncio.run(repo.create_proposal("release_hold", "TXN-1002", "ok", "a@x"))


def test_analyst_cannot_approve(make_client, repo):
    p = seed(repo)
    client, _ = make_client([], role="analyst")
    # override replaces current_user only; approver dep checks role from it
    assert client.post(f"/api/proposals/{p['id']}/approve").status_code == 403
    assert repo.proposals[str(p["id"])]["status"] == "pending"


def test_approve_calls_payments_with_proposal_id_as_idempotency_key(make_client, repo, monkeypatch):
    calls = []

    async def fake(action, txn, key, client=None, expected_version=None):
        calls.append((action, txn, key))
        return {"id": txn, "status": "released"}

    monkeypatch.setattr(payments, "execute", fake)
    p = seed(repo)
    client, _ = make_client([], role="approver")
    r = client.post(f"/api/proposals/{p['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "executed" and r.json()["txnId"] == "TXN-1002"
    assert calls == [("release_hold", "TXN-1002", str(p["id"]))]
    assert client.post(f"/api/proposals/{p['id']}/approve").status_code == 409  # no double execute
    assert len(calls) == 1


def test_payments_failure_marks_failed(make_client, repo, monkeypatch):
    async def fake(*a, **k):
        raise payments.PaymentsError("payments 409: wrong state")

    monkeypatch.setattr(payments, "execute", fake)
    p = seed(repo)
    client, _ = make_client([], role="approver")
    r = client.post(f"/api/proposals/{p['id']}/approve")
    assert r.json()["status"] == "failed" and "409" in r.json()["result"]


def test_reject_and_unknown(make_client, repo):
    p = seed(repo)
    client, _ = make_client([], role="approver")
    assert client.post(f"/api/proposals/{p['id']}/reject").json()["status"] == "rejected"
    assert client.post("/api/proposals/nope/reject").status_code == 404
    assert [e["event"] for e in client.get("/api/audit").json()] == ["proposal_rejected"]
    assert len(client.get("/api/proposals").json()) == 1


def test_unauthenticated_401():
    from fastapi.testclient import TestClient
    from app import main
    main.app.dependency_overrides.clear()
    assert TestClient(main.app).get("/api/proposals").status_code == 401


def test_audit_verify_is_approver_only_and_proxies_payments(make_client, monkeypatch):
    async def fake(client=None):
        return {"valid": True, "checked_entries": 3}

    monkeypatch.setattr(payments, "verify_audit", fake)
    assert make_client([], role="analyst")[0].get("/api/audit/verify").status_code == 403
    r = make_client([], role="approver")[0].get("/api/audit/verify")
    assert r.status_code == 200 and r.json() == {"valid": True, "checked_entries": 3}
