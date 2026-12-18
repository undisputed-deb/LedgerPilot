from dataclasses import dataclass

import httpx
from fastapi import Depends, Header, HTTPException

from .config import env

ROLES = {"analyst", "approver"}


@dataclass(frozen=True)
class User:
    id: str
    email: str
    role: str


async def verify_token(token: str) -> User:
    """Ask Supabase who owns this token."""
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(
            f"{env('SUPABASE_URL')}/auth/v1/user",
            headers={"Authorization": f"Bearer {token}", "apikey": env("SUPABASE_PUBLISHABLE_KEY")},
        )
    if r.status_code != 200:
        raise HTTPException(401, "invalid token")
    u = r.json()
    role = (u.get("app_metadata") or {}).get("role")
    if role not in ROLES:
        raise HTTPException(403, "no role")
    return User(u["id"], u.get("email", u["id"]), role)


async def current_user(authorization: str = Header(default="")) -> User:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "missing bearer token")
    return await verify_token(token)


async def approver(user: User = Depends(current_user)) -> User:
    if user.role != "approver":
        raise HTTPException(403, "approver only")
    return user
