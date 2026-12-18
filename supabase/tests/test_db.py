"""Integration test against DATABASE_URL (run apply.py + ingest.py first). uv run pytest -q"""
import os
import sys
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv
from fastembed import TextEmbedding

sys.path.insert(0, str(Path(__file__).parent.parent))
from ingest import MODEL, vec_literal  # noqa: E402

load_dotenv(Path(__file__).parent.parent.parent / ".env")
_model = TextEmbedding(MODEL)


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        yield c


def search(conn, q, n=3):
    v = vec_literal(next(iter(_model.query_embed(q))))
    return conn.execute("select id, title, score from ledger.search_docs(%s, %s::extensions.vector, %s)", (q, v, n)).fetchall()


def test_seed_transactions(conn):
    rows = dict(conn.execute("select id, status from ledger.transactions where id in ('TXN-1001','TXN-1002','TXN-1003','TXN-1004')").fetchall())
    assert rows == {"TXN-1001": "declined", "TXN-1002": "held", "TXN-1003": "approved", "TXN-1004": "held"}
    assert conn.execute("select count(*) from ledger.transactions").fetchone()[0] >= 15


def test_chunks_ingested(conn):
    assert conn.execute("select count(distinct doc) from ledger.doc_chunks").fetchone()[0] == 5


@pytest.mark.parametrize("q,expected", [
    ("how do I release a held transaction", "DOC-holds-"),
    ("can a declined payment be refunded", "DOC-refunds-"),
    ("what risk score gets auto declined", "DOC-risk-scoring-"),
    ("who can approve a proposal", "DOC-escalation-"),
])
def test_hybrid_search_top3(conn, q, expected):
    ids = [r[0] for r in search(conn, q)]
    assert any(i.startswith(expected) for i in ids), ids


def test_search_scores_ordered_and_limited(conn):
    rows = search(conn, "refund limit approver", 2)
    assert len(rows) == 2 and rows[0][2] >= rows[1][2]


def test_rls_enabled_no_policies(conn):
    assert conn.execute("select count(*) from pg_tables where schemaname='ledger' and not rowsecurity").fetchone()[0] == 0
    assert conn.execute("select count(*) from pg_policies where schemaname='ledger'").fetchone()[0] == 0
