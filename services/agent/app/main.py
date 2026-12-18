import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

import httpx

from . import governance, payments
from .config import env
from .agent import camel, run_agent
from .auth import User, approver, current_user
from .embed import embed
from .redact import Redactor, install_log_filter
from .repo import Repo

log = logging.getLogger(__name__)


class Deps:
    """Wired at startup; tests override app.state.deps."""
    repo: Repo


@asynccontextmanager
async def lifespan(app: FastAPI):
    install_log_filter()  # here, after uvicorn has configured its loggers
    d = Deps()
    d.repo = await Repo.connect()
    app.state.deps = d
    yield
    await d.repo.pool.close()


app = FastAPI(title="LedgerPilot agent", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"]
)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/chat")
async def chat(body: ChatIn, user: User = Depends(current_user)):
    d: Deps = app.state.deps
    # ponytail: check-then-record, so concurrent requests can overrun; reserve tokens up front if that matters
    if await d.repo.tokens_used(user.id, governance.today()) >= governance.daily_budget():
        raise HTTPException(429, "daily token budget exhausted",
                            headers={"Retry-After": str(governance.seconds_to_midnight())})
    redactor = Redactor()

    async def gen():
        try:
            await d.repo.audit(user.email, "chat", {"message": redactor.redact(body.message)})
            async for ev, data in run_agent(body.message, user, d.repo, embed, redactor):
                yield sse(ev, data)
        except Exception as e:  # surface to client, never leak internals
            log.warning("chat failed: %s", type(e).__name__)
            yield sse("error", {"message": f"agent failed: {type(e).__name__}"})
        yield sse("done", {})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/proposals")
async def proposals(user: User = Depends(current_user)):
    return [camel(p) for p in await app.state.deps.repo.list_proposals()]


async def _decide(pid: str, user: User, approve: bool):
    repo = app.state.deps.repo
    try:
        existing = await repo.get_proposal(pid)
    except Exception:  # malformed uuid
        raise HTTPException(404, "proposal not found")
    if not existing:
        raise HTTPException(404, "proposal not found")
    p = await repo.decide_proposal(pid, "executed" if approve else "rejected", user.email)
    if not p:
        raise HTTPException(409, "proposal already decided")
    if not approve:
        await repo.audit(user.email, "proposal_rejected", {"id": pid})
        return camel(p)
    await repo.audit(user.email, "proposal_approved", {"id": pid})
    try:
        res = await payments.execute(p["action"], p["txn_id"], pid, expected_version=p.get("expected_txn_version"))
        await repo.finish_proposal(pid, "executed", json.dumps(res, default=str))
        await repo.audit(user.email, "proposal_executed", {"id": pid})
    except payments.PaymentsError as e:
        error = Redactor().redact(str(e))
        await repo.finish_proposal(pid, "failed", error)
        await repo.audit(user.email, "proposal_failed", {"id": pid, "error": error})
        if isinstance(e, payments.StaleProposal):
            return JSONResponse(payments.STALE_BODY, status_code=409)
    return camel(await repo.get_proposal(pid))


@app.post("/api/proposals/{pid}/approve")
async def approve(pid: str, user: User = Depends(approver)):
    return await _decide(pid, user, True)


@app.post("/api/proposals/{pid}/reject")
async def reject(pid: str, user: User = Depends(approver)):
    return await _decide(pid, user, False)


@app.get("/api/status")
async def status(user: User = Depends(current_user)):
    """Any HTTP answer from payments counts as up; only a connection failure is down."""
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            await c.get(f"{env('PAYMENTS_URL', 'http://localhost:8081')}/actuator/health")
        pay = "up"
    except httpx.HTTPError:
        pay = "down"
    return {"agent": "up", "payments": pay, "pii_redaction": "active"}


@app.get("/api/transactions")
async def transactions(status: str | None = None, user: User = Depends(current_user)):
    return [camel(t) for t in await app.state.deps.repo.list_transactions(status, 100)]


@app.get("/api/usage")
async def usage(user: User = Depends(current_user)):
    used = await app.state.deps.repo.tokens_used(user.id, governance.today())
    return {"used": used, "budget": governance.daily_budget()}


@app.get("/api/audit")
async def audit(user: User = Depends(current_user)):
    return [camel(a) for a in await app.state.deps.repo.list_audit()]


@app.get("/api/audit/verify")
async def audit_verify(user: User = Depends(approver)):
    try:
        return await payments.verify_audit()
    except payments.PaymentsError:
        raise HTTPException(502, "payments service unavailable")


@app.get("/decisions/{key}/replay")
async def replay(key: str, user: User = Depends(approver)):
    repo = app.state.deps.repo
    try:
        uuid.UUID(key)
    except ValueError:
        raise HTTPException(404, "decision not found")
    snapshot = await repo.find_snapshot(key)
    if not snapshot:
        raise HTTPException(404, "decision not found")
    pid = str(snapshot["proposal_id"])
    return {
        "snapshot": camel(snapshot),
        "proposal": camel(await repo.get_proposal(pid)),
        "audit": [camel(a) for a in await repo.audit_for(pid)],
    }
