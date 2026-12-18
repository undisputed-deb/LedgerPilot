"""Postgres access (schema ledger). Tests swap this for a fake with the same methods."""
import json

import asyncpg

from .config import env

TXN_COLS = "id, customer_id, amount_cents, currency, merchant, status, decline_reason, risk_score, created_at, version"


class Repo:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def connect(cls) -> "Repo":
        # statement_cache_size=0: safe behind pgbouncer-style poolers
        async def init(c):
            await c.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")

        return cls(await asyncpg.create_pool(env("DATABASE_URL"), min_size=1, max_size=5, statement_cache_size=0, init=init))

    async def search_docs(self, query: str, embedding: list[float], n: int = 4) -> list[dict]:
        vec = "[" + ",".join(f"{x:.6f}" for x in embedding) + "]"
        rows = await self.pool.fetch(
            "select id, title, content, score from ledger.search_docs($1, $2::extensions.vector, $3)", query, vec, n
        )
        return [dict(r) for r in rows]

    async def get_transaction(self, txn_id: str) -> dict | None:
        r = await self.pool.fetchrow(f"select {TXN_COLS} from ledger.transactions where id=$1", txn_id)
        return dict(r) if r else None

    async def list_transactions(self, status: str | None, limit: int) -> list[dict]:
        rows = await self.pool.fetch(
            f"select {TXN_COLS} from ledger.transactions where ($1::text is null or status=$1) "
            "order by created_at desc limit $2",
            status, limit,
        )
        return [dict(r) for r in rows]

    async def create_proposal(self, action: str, txn_id: str, reason: str, requested_by: str,
                              expected_txn_version: int | None, snapshot: dict) -> dict:
        """Proposal and its decision snapshot commit together."""
        async with self.pool.acquire() as c, c.transaction():
            r = await c.fetchrow(
                "insert into ledger.proposals(action, txn_id, reason, requested_by, expected_txn_version) "
                "values($1,$2,$3,$4,$5) returning *",
                action, txn_id, reason, requested_by, expected_txn_version,
            )
            await c.execute(
                "insert into ledger.decision_snapshots(proposal_id, user_id, prompt_hash, system_prompt_version, "
                "model_id, retrieved_chunks, policy_version_hash, guardrails_passed) values($1,$2,$3,$4,$5,$6,$7,$8)",
                r["id"], snapshot["user_id"], snapshot["prompt_hash"], snapshot["system_prompt_version"],
                snapshot["model_id"], snapshot["retrieved_chunks"], snapshot["policy_version_hash"],
                snapshot["guardrails_passed"],
            )
        return dict(r)

    async def find_snapshot(self, key: str) -> dict | None:
        """key = snapshot id or proposal id."""
        r = await self.pool.fetchrow(
            "select * from ledger.decision_snapshots where id=$1::uuid or proposal_id=$1::uuid "
            "order by created_at desc limit 1", key,
        )
        return dict(r) if r else None

    async def audit_for(self, proposal_id: str) -> list[dict]:
        rows = await self.pool.fetch("select * from ledger.audit_log where detail->>'id'=$1 order by id", proposal_id)
        return [dict(r) for r in rows]

    async def policy_version_hash(self) -> str:
        return await self.pool.fetchval(
            "select encode(sha256(convert_to(coalesce(jsonb_agg(jsonb_build_array(id, content) order by id), '[]')::text, "
            "'UTF8')), 'hex') from ledger.doc_chunks"
        )

    async def tokens_used(self, user_id: str, day) -> int:
        return await self.pool.fetchval(
            "select tokens_used from ledger.token_usage where user_id=$1 and window_date=$2", user_id, day
        ) or 0

    async def add_usage(self, user_id: str, day, tokens: int, cost: float) -> None:
        await self.pool.execute(
            "insert into ledger.token_usage(user_id, window_date, tokens_used, estimated_cost_usd) "
            "values($1,$2,$3,$4::float8::numeric) on conflict (user_id, window_date) do update set "
            "tokens_used = token_usage.tokens_used + excluded.tokens_used, "
            "estimated_cost_usd = token_usage.estimated_cost_usd + excluded.estimated_cost_usd",
            user_id, day, tokens, cost,
        )

    async def list_proposals(self) -> list[dict]:
        return [dict(r) for r in await self.pool.fetch("select * from ledger.proposals order by created_at desc limit 100")]

    async def get_proposal(self, pid: str) -> dict | None:
        r = await self.pool.fetchrow("select * from ledger.proposals where id=$1::uuid", pid)
        return dict(r) if r else None

    async def decide_proposal(self, pid: str, status: str, decided_by: str) -> dict | None:
        """Atomic pending -> status. Returns None if already decided (double-click safe)."""
        r = await self.pool.fetchrow(
            "update ledger.proposals set status=$2, decided_by=$3, decided_at=now() "
            "where id=$1::uuid and status='pending' returning *",
            pid, status, decided_by,
        )
        return dict(r) if r else None

    async def finish_proposal(self, pid: str, status: str, result: str) -> None:
        await self.pool.execute("update ledger.proposals set status=$2, result=$3 where id=$1::uuid", pid, status, result)

    async def audit(self, actor: str, event: str, detail: dict) -> None:
        await self.pool.execute(
            "insert into ledger.audit_log(actor, event, detail) values($1,$2,$3::jsonb)", actor, event, json.loads(json.dumps(detail, default=str))
        )

    async def list_audit(self) -> list[dict]:
        return [dict(r) for r in await self.pool.fetch("select * from ledger.audit_log order by id desc limit 50")]
