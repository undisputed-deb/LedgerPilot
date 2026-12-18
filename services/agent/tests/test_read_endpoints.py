def test_transactions_and_usage_readable_by_analyst(make_client):
    client, _ = make_client([], role="analyst")
    r = client.get("/api/transactions")
    assert r.status_code == 200 and isinstance(r.json(), list)
    u = client.get("/api/usage").json()
    assert set(u) == {"used", "budget"}


def test_status_reports_payments_down_when_unreachable(make_client, monkeypatch):
    monkeypatch.setenv("PAYMENTS_URL", "http://127.0.0.1:1")
    client, _ = make_client([], role="analyst")
    assert client.get("/api/status").json() == {"agent": "up", "payments": "down", "pii_redaction": "active"}
