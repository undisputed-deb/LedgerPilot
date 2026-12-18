import httpx

from .config import env

PATHS = {"release_hold": "release-hold", "refund": "refund"}


STALE_BODY = {"error": "STALE_PROPOSAL", "message": "Transaction state changed since proposal was created."}


class PaymentsError(Exception):
    pass


class StaleProposal(PaymentsError):
    def __init__(self):
        super().__init__(STALE_BODY["error"])


def _is_stale(r: httpx.Response) -> bool:
    try:
        return r.status_code == 409 and r.json().get("error") == STALE_BODY["error"]
    except (ValueError, AttributeError):  # non-JSON or non-object body
        return False


async def execute(action: str, txn_id: str, idem_key: str, client: httpx.AsyncClient | None = None,
                  expected_version: int | None = None) -> dict:
    """Call the Java payments service. Idempotency-Key = proposal id, so retries replay safely."""
    base = env("PAYMENTS_URL", "http://localhost:8081")
    headers = {"X-Service-Token": env("PAYMENTS_SERVICE_TOKEN"), "Idempotency-Key": idem_key}
    if expected_version is not None:
        headers["X-Expected-Version"] = str(expected_version)
    c = client or httpx.AsyncClient(timeout=15)
    try:
        r = await c.post(f"{base}/v1/transactions/{txn_id}/{PATHS[action]}", headers=headers)
    except httpx.HTTPError as e:
        raise PaymentsError(f"payments unreachable: {type(e).__name__}") from e
    finally:
        if client is None:
            await c.aclose()
    if _is_stale(r):
        raise StaleProposal()
    if r.status_code != 200:
        raise PaymentsError(f"payments {r.status_code}: {r.text[:200]}")
    return r.json()


async def verify_audit(client: httpx.AsyncClient | None = None) -> dict:
    """Ask the payments service to walk the audit hash chain."""
    c = client or httpx.AsyncClient(timeout=15)
    try:
        r = await c.get(f"{env('PAYMENTS_URL', 'http://localhost:8081')}/audit/verify",
                        headers={"X-Service-Token": env("PAYMENTS_SERVICE_TOKEN")})
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as e:
        raise PaymentsError(f"payments unreachable: {type(e).__name__}") from e
    finally:
        if client is None:
            await c.aclose()
