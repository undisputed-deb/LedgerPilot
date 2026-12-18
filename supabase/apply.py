"""Apply migrations/*.sql then seed/seed.sql to DATABASE_URL. Idempotent. Usage: uv run python apply.py"""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")


def main() -> None:
    files = sorted((HERE / "migrations").glob("*.sql")) + [HERE / "seed" / "seed.sql"]
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        for f in files:
            conn.execute(f.read_text())
            print("applied", f.name)


if __name__ == "__main__":
    main()
