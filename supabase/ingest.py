"""Chunk docs/*.md by '## ' section, embed locally (fastembed bge-small), upsert into ledger.doc_chunks.
Usage: uv run python ingest.py"""
import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from fastembed import TextEmbedding

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")
MODEL = "BAAI/bge-small-en-v1.5"


def chunks(path: Path) -> list[tuple[str, str, str, str]]:
    """(id, doc, title, content) per '## ' section."""
    title, *sections = re.split(r"^## ", path.read_text(), flags=re.M)
    title = title.removeprefix("# ").strip()
    doc = path.stem
    return [(f"DOC-{doc}-{i}", doc, f"{title}: {s.split(chr(10), 1)[0].strip()}", s.split("\n", 1)[1].strip())
            for i, s in enumerate(sections, 1)]


def vec_literal(v) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def main() -> None:
    rows = [c for p in sorted((HERE / "docs").glob("*.md")) for c in chunks(p)]
    vecs = list(TextEmbedding(MODEL).embed([f"{r[2]}. {r[3]}" for r in rows]))
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        for (id_, doc, title, content), v in zip(rows, vecs, strict=True):
            conn.execute(
                """insert into ledger.doc_chunks (id, doc, title, content, embedding)
                   values (%s,%s,%s,%s,%s::extensions.vector)
                   on conflict (id) do update set doc=excluded.doc, title=excluded.title,
                     content=excluded.content, embedding=excluded.embedding""",
                (id_, doc, title, content, vec_literal(v)))
        # drop chunks of sections that no longer exist
        conn.execute("delete from ledger.doc_chunks where id <> all(%s)", ([r[0] for r in rows],))
    print(f"ingested {len(rows)} chunks")


if __name__ == "__main__":
    main()
