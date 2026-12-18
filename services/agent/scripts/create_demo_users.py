"""Create/update demo users analyst@ledgerpilot.demo and approver@ledgerpilot.demo in Supabase Auth.
Usage: uv run python scripts/create_demo_users.py   (reads SUPABASE_URL, SUPABASE_SECRET_KEY; optional DEMO_PASSWORD)"""
import os
import secrets
import sys

import httpx

USERS = {"analyst@ledgerpilot.demo": "analyst", "approver@ledgerpilot.demo": "approver"}


def main() -> int:
    base, key = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SECRET_KEY"]
    password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(12)
    h = {"apikey": key, "Authorization": f"Bearer {key}"}
    with httpx.Client(base_url=f"{base}/auth/v1/admin", headers=h, timeout=15) as c:
        existing = {u["email"]: u["id"] for u in c.get("/users", params={"per_page": 200}).raise_for_status().json()["users"]}
        for email, role in USERS.items():
            body = {"email": email, "password": password, "email_confirm": True, "app_metadata": {"role": role}}
            r = c.put(f"/users/{existing[email]}", json=body) if email in existing else c.post("/users", json=body)
            r.raise_for_status()
            print(f"{'updated' if email in existing else 'created'} {email} role={role}")
    print(f"password: {password}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
