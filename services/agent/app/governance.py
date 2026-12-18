"""Token budget, cost and decision snapshots. Pure helpers; storage lives in repo.py."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from .config import env

SYSTEM_PROMPT_VERSION = "v2"
MAX_RISK_SCORE = 85  # supabase/docs/risk-scoring.md; payments enforces it, we only record it


def sha256(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def today():
    return datetime.now(timezone.utc).date()


def seconds_to_midnight() -> int:
    now = datetime.now(timezone.utc)
    midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), timezone.utc)
    return max(1, int((midnight - now).total_seconds()))


def daily_budget() -> int:
    return int(env("DAILY_TOKEN_BUDGET", "200000"))


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    # defaults: Groq gpt-oss-120b list price per million tokens
    rate_in = float(env("LLM_INPUT_COST_PER_MILLION", "0.15"))
    rate_out = float(env("LLM_OUTPUT_COST_PER_MILLION", "0.60"))
    return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000


def guardrails(txn: dict) -> dict:
    return {
        "pii_redacted": True,
        "action_allowed": True,
        "transaction_exists": True,
        "human_approval_required": True,
        "transaction_status": txn.get("status"),
        "risk_rule_passed": txn["risk_score"] <= MAX_RISK_SCORE,
    }
