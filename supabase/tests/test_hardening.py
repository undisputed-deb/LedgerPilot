"""Hardening migration tests against DATABASE_URL. Every test rolls back: nothing is left behind."""
import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent.parent / ".env")

INSERT = "insert into ledger.audit_log (actor, event, detail) values (%s, %s, %s::jsonb) returning id, prev_hash, entry_hash"
BROKEN = """
select count(*) from (
  select prev_hash, entry_hash, lag(entry_hash, 1, 'GENESIS') over (order by id) as want_prev,
         ledger.audit_hash(prev_hash, actor, event, detail, created_at) as want_hash
  from ledger.audit_log) t
where prev_hash is distinct from want_prev or entry_hash is distinct from want_hash
"""


@pytest.fixture
def conn():
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        yield c
        c.rollback()


def one(conn, sql, params=None):
    return conn.execute(sql, params).fetchone()


def test_audit_chain_links_and_detects_tampering(conn):
    a = one(conn, INSERT, ("t", "a", "{}"))
    b = one(conn, INSERT, ("t", "b", '{"k": 1}'))
    assert b[0] > a[0] and b[1] == a[2] and len(b[2]) == 64
    assert one(conn, BROKEN)[0] == 0
    conn.execute("update ledger.audit_log set detail = '{\"k\": 2}' where id = %s", (b[0],))
    assert one(conn, BROKEN)[0] == 1


def test_client_cannot_supply_hashes(conn):
    row = one(conn, "insert into ledger.audit_log (actor, event, prev_hash, entry_hash) "
                    "values ('t', 'x', 'forged', 'forged') returning prev_hash, entry_hash")
    assert "forged" not in row


def test_hash_separates_fields_and_ignores_timezone(conn):
    q = "select ledger.audit_hash('GENESIS', %s, %s, '{}', '2026-01-01 00:00:00+00')"
    first = one(conn, q, ("ab", "c"))[0]
    assert first != one(conn, q, ("a", "bc"))[0]
    conn.execute("set local timezone = 'Asia/Kolkata'")
    assert one(conn, q, ("ab", "c"))[0] == first


def test_concurrent_inserts_are_serialised(conn):
    conn.execute(INSERT, ("t", "holder", "{}"))
    with psycopg.connect(os.environ["DATABASE_URL"]) as other:
        other.execute("set local lock_timeout = '500ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            other.execute(INSERT, ("t", "waiter", "{}"))
        other.rollback()


def test_update_bumps_version(conn):
    q = "update ledger.transactions set status = status, version = 99 where id = 'TXN-1002' returning version"
    before = one(conn, "select version from ledger.transactions where id = 'TXN-1002'")[0]
    assert one(conn, q)[0] == before + 1


def test_reseed_keeps_versions(conn):
    conn.execute((Path(__file__).parent.parent / "seed" / "seed.sql").read_text())
    before = conn.execute("select id, version from ledger.transactions order by id").fetchall()
    conn.execute((Path(__file__).parent.parent / "seed" / "seed.sql").read_text())
    assert conn.execute("select id, version from ledger.transactions order by id").fetchall() == before


@pytest.mark.parametrize("sql", [
    "update ledger.decision_snapshots set model_id = 'x'",
    "delete from ledger.decision_snapshots",
    "truncate ledger.decision_snapshots",
])
def test_snapshots_are_immutable(conn, sql):
    conn.execute("insert into ledger.decision_snapshots (user_id) values ('t')")
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(sql)


def test_new_columns_and_locked_down(conn):
    cols = {tuple(r) for r in conn.execute(
        "select table_name, column_name from information_schema.columns where table_schema = 'ledger'").fetchall()}
    assert {("proposals", "expected_txn_version"), ("token_usage", "estimated_cost_usd")} <= cols
    assert one(conn, "select count(*) from information_schema.role_table_grants "
                     "where table_schema = 'ledger' and grantee in ('anon', 'authenticated')")[0] == 0
    assert not one(conn, "select has_function_privilege('anon', "
                         "'ledger.audit_hash(text,text,text,jsonb,timestamptz)', 'execute')")[0]
