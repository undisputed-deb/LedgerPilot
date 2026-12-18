"""Live hardening checks against docker compose and the real DB. Reads .env, restores what it alters.

Run from the repo root (only when the lead says so):
    docker compose up -d --build
    uv run --project services/agent python scripts/verify/verify.py

Left behind on purpose: audit_log rows and decision_snapshots (append-only by design) and
transaction `version` numbers (the DB trigger only counts up).
"""
import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
AGENT = "http://127.0.0.1:8000"
PAYMENTS = "http://127.0.0.1:8081"
TXNS = ["TXN-1004", "TXN-1014"]  # held, risk <= 85
CARD, EMAIL = "4111 1111 1111 1111", "jane.doe@example.com"
BY = "verify-script"
SECRET_NAME = re.compile(r"KEY|TOKEN|PASSWORD|SECRET|URL")


def load_env(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("\"'")
    return out


def scrub(text: str, env: dict[str, str]) -> str:
    for k, v in env.items():
        if SECRET_NAME.search(k) and len(v) >= 6:
            text = text.replace(v, "***")
    return text


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    events = []
    for block in raw.split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.splitlines() if ": " in l)
        if "event" in lines:
            events.append((lines["event"], json.loads(lines.get("data", "{}"))))
    return events


def table(rows: list[tuple[str, bool, str]]) -> str:
    out = ["| check | result | detail |", "|---|---|---|"]
    for name, ok, detail in rows:
        detail = detail.replace("|", "/").replace("\n", " ")[:160]
        out.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")
    return "\n".join(out)


def compose(*args: str, stdin: str | None = None, extra_env: dict | None = None) -> str:
    r = subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, input=stdin, capture_output=True, text=True,
        timeout=600, env={**os.environ, **(extra_env or {})},
    )
    if r.returncode:
        raise RuntimeError(f"compose {args[0]} failed: {r.stderr[-300:]}")
    return r.stdout


async def wait_healthy(c: httpx.AsyncClient) -> None:
    for url in (AGENT, PAYMENTS):
        for _ in range(90):
            try:
                if (await c.get(f"{url}/health")).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1)
        else:
            raise RuntimeError(f"{url} not healthy")


async def login(c: httpx.AsyncClient, env: dict, who: str) -> tuple[dict, str, str]:
    email = f"{who}@ledgerpilot.demo"
    r = await c.post(
        f"{env['SUPABASE_URL'].rstrip('/')}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": env["SUPABASE_PUBLISHABLE_KEY"]},
        json={"email": email, "password": env["DEMO_PASSWORD"]},
    )
    r.raise_for_status()
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"], email


async def chat(c: httpx.AsyncClient, auth: dict, message: str) -> tuple[httpx.Response, list]:
    r = await c.post(f"{AGENT}/api/chat", headers=auth, json={"message": message})
    return r, parse_sse(r.text) if r.status_code == 200 else []


class Run:
    def __init__(self, env, c, db):
        self.env, self.c, self.db = env, c, db
        self.rows: list[tuple[str, bool, str]] = []
        self.proposals: list[str] = []

    def record(self, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append((name, bool(ok), scrub(detail, self.env)))

    async def propose(self, txn_id: str) -> str:
        """Insert directly so the approval tests do not depend on what the LLM decides to do."""
        pid = str(await self.db.fetchval(
            "insert into ledger.proposals(action, txn_id, reason, requested_by, expected_txn_version) "
            "select 'release_hold', id, 'verification', $2, version from ledger.transactions where id=$1 returning id",
            txn_id, BY,
        ))
        self.proposals.append(pid)
        return pid

    async def auth_and_citations(self):
        url = f"{AGENT}/api/proposals"
        r = await self.c.get(url)
        self.record("1a no token -> 401", r.status_code == 401, str(r.status_code))
        r = await self.c.get(url, headers={"Authorization": "Bearer not-a-token"})
        self.record("1b bad token -> 401", r.status_code == 401, str(r.status_code))
        pid = await self.propose("TXN-1004")
        r = await self.c.post(f"{url}/{pid}/approve", headers=self.analyst)
        self.record("1c analyst approve -> 403", r.status_code == 403, str(r.status_code))
        r = await self.c.post(f"{url}/{pid}/approve", headers=self.approver)
        got = r.json().get("status") if r.status_code == 200 else r.text
        self.record("1d approver approve -> executed", got == "executed", f"{r.status_code} {got}")
        r = await self.c.post(f"{url}/{pid}/approve", headers=self.approver)
        self.record("1e double approve -> 409", r.status_code == 409, str(r.status_code))
        r, ev = await chat(self.c, self.analyst, "Why was TXN-1001 declined? Cite the policy.")
        ids = [d.get("id", "") for e, d in ev if e == "citation"]
        errors = [d for e, d in ev if e == "error"]
        ok = ids and not errors and all(re.match(r"(TXN|DOC)-", i) for i in ids)
        self.record("1f cited answer", ok, f"{r.status_code} citations={ids} errors={errors}")

    async def audit_chain(self):
        async def verify() -> dict:
            r = await self.c.get(f"{PAYMENTS}/audit/verify", headers={"X-Service-Token": self.env["PAYMENTS_SERVICE_TOKEN"]})
            return r.json() if r.status_code == 200 else {"status": r.status_code}

        before = await verify()
        self.record("2a audit chain valid", before.get("valid") is True, json.dumps(before))
        row = await self.db.fetchrow(
            "select id, detail::text as detail from ledger.audit_log "
            "where jsonb_typeof(detail)='object' order by id desc limit 1"
        )
        try:
            await self.db.execute(
                "update ledger.audit_log set detail = detail || '{\"tampered\":true}'::jsonb where id=$1", row["id"])
            after = await verify()
            self.record("2b tampered row detected", after.get("valid") is False and after.get("first_invalid_id") == row["id"],
                        f"row {row['id']}: {json.dumps(after)}")
        finally:
            await self.db.execute("update ledger.audit_log set detail=$2::text::jsonb where id=$1", row["id"], row["detail"])
        restored = await verify()
        self.record("2c chain valid after restore", restored.get("valid") is True, json.dumps(restored))

    async def stale_proposal(self):
        pid = await self.propose("TXN-1014")
        # same value back: only the version trigger changes anything
        await self.db.execute("update ledger.transactions set risk_score=risk_score where id='TXN-1014'")
        r = await self.c.post(f"{AGENT}/api/proposals/{pid}/approve", headers=self.approver)
        ok = r.status_code == 409 and r.json().get("error") == "STALE_PROPOSAL"
        self.record("3a modified txn -> 409 STALE_PROPOSAL", ok, f"{r.status_code} {r.text}")
        p = await self.db.fetchval("select status from ledger.proposals where id=$1::uuid", pid)
        t = await self.db.fetchval("select status from ledger.transactions where id='TXN-1014'")
        self.record("3b proposal failed, txn still held", (p, t) == ("failed", "held"), f"proposal={p} txn={t}")

    async def redaction(self):
        message = f"My card is {CARD} and my email is {EMAIL}. Why was TXN-1001 declined?"
        # Runs inside the agent container: wrap llm.stream_chat before app.agent is imported, then call the real app.
        code = f"""
import asyncio, json, httpx
import app.llm as llm
real, seen = llm.stream_chat, []
async def spy(messages, tools):
    seen.append(json.dumps(messages, default=str))
    async for item in real(messages, tools):
        yield item
llm.stream_chat = spy
from app import auth, main
main.app.dependency_overrides[auth.current_user] = lambda: auth.User({BY!r}, {BY!r}, "analyst")
async def run():
    async with main.app.router.lifespan_context(main.app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t", timeout=120) as c:
            await c.post("/api/chat", json={{"message": {message!r}}})
    print("SPY" + json.dumps(seen))
asyncio.run(run())
"""
        out = await asyncio.to_thread(compose, "exec", "-T", "agent", ".venv/bin/python", "-", stdin=code)
        seen = json.loads(out.rsplit("SPY", 1)[1])
        sent = "".join(seen)
        leaked = [n for n, v in (("card", CARD), ("email", EMAIL)) if v in sent]
        ok = seen and not leaked and "<CARD_1>" in sent and "<EMAIL_1>" in sent
        self.record("4a LLM input redacted", ok, f"llm calls={len(seen)} leaked={leaked}")
        stored = await self.db.fetchval(
            "select count(*) from ledger.audit_log where actor=$1 and (strpos(detail::text,$2)>0 or strpos(detail::text,$3)>0)",
            BY, CARD, EMAIL)
        logged = await self.db.fetchval("select count(*) from ledger.audit_log where actor=$1", BY)
        self.record("4b audit log redacted", logged and not stored, f"rows={logged} with raw values={stored}")

    async def failover(self):
        fallback = self.env.get("GROQ_FALLBACK_MODEL") or "openai/gpt-oss-20b"
        recreate = ("up", "-d", "--force-recreate", "--no-deps", "agent")
        try:
            await asyncio.to_thread(compose, *recreate, extra_env={"LLM_SIMULATE_GROQ_FAILURE": "1"})
            await wait_healthy(self.c)
            _, ev = await chat(self.c, self.analyst, "Why was TXN-1001 declined?")
        finally:
            await asyncio.to_thread(compose, *recreate, extra_env={"LLM_SIMULATE_GROQ_FAILURE": ""})
            await wait_healthy(self.c)
        fails = [d for e, d in ev if e == "failover"]
        self.record("5a failover event to fallback", fails and fails[0].get("to") == fallback, json.dumps(fails))
        answered = any(e == "token" for e, _ in ev) and not any(e == "error" for e, _ in ev)
        self.record("5b fallback answered", answered, f"events={sorted({e for e, _ in ev})}")

    async def budget(self):
        today = datetime.now(timezone.utc).date()
        keys = list(self.analyst_ids)  # contract does not say whether user_id is the uuid or the email
        saved = await self.db.fetch(
            "select * from ledger.token_usage where user_id=any($1) and window_date=$2", keys, today)
        try:
            for k in keys:
                await self.db.execute(
                    "insert into ledger.token_usage(user_id, window_date, tokens_used) values($1,$2,1000000000000) "
                    "on conflict (user_id, window_date) do update set tokens_used=excluded.tokens_used", k, today)
            r, _ = await chat(self.c, self.analyst, "hello")
            retry = r.headers.get("retry-after", "")
            ok = r.status_code == 429 and retry.isdigit() and 0 < int(retry) <= 86400
            self.record("6 budget exceeded -> 429 + Retry-After", ok, f"{r.status_code} retry-after={retry}")
        finally:
            await self.db.execute("delete from ledger.token_usage where user_id=any($1) and window_date=$2", keys, today)
            for row in saved:
                await self.db.execute(
                    "insert into ledger.token_usage(user_id, window_date, tokens_used, estimated_cost_usd) values($1,$2,$3,$4)",
                    row["user_id"], row["window_date"], row["tokens_used"], row["estimated_cost_usd"])


async def main() -> int:
    import asyncpg  # only the live run needs it

    env = load_env(ROOT / ".env")
    db = await asyncpg.connect(env["DATABASE_URL"], statement_cache_size=0)
    saved, run = [], None
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            run = Run(env, c, db)
            await wait_healthy(c)
            run.analyst, uid, email = await login(c, env, "analyst")
            run.analyst_ids = (uid, email)
            run.approver, _, _ = await login(c, env, "approver")
            saved = await db.fetch("select id, status from ledger.transactions where id=any($1)", TXNS)
            await db.execute("update ledger.transactions set status='held' where id=any($1) and status<>'held'", TXNS)
            # budget runs last so it cannot block the chat checks
            for step in (run.auth_and_citations, run.audit_chain, run.stale_proposal,
                         run.redaction, run.failover, run.budget):
                try:
                    await step()
                except Exception as e:  # one broken check must not hide the others
                    run.record(step.__name__, False, f"{type(e).__name__}: {e}")
    except Exception as e:
        print(scrub(f"setup failed: {type(e).__name__}: {e}", env))
        return 2
    finally:
        for row in saved:
            await db.execute(
                "update ledger.transactions set status=$2 where id=$1 and status<>$2", row["id"], row["status"])
        if run:
            await db.execute("delete from ledger.idempotency_keys where key=any($1)", run.proposals)
            await db.execute("delete from ledger.proposals where id=any($1::uuid[])", run.proposals)
            await db.execute("delete from ledger.token_usage where user_id=$1", BY)
        await db.close()
    print(table(run.rows))
    return 0 if run.rows and all(ok for _, ok, _ in run.rows) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
