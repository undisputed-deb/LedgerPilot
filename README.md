# LedgerPilot

An AI assistant for payments operations. Ask "why is TXN-1004 on hold?" and it answers with cited sources. If it proposes a release or refund, a human approver has to approve it before anything changes. Every step lands in a tamper-evident audit log. All data is synthetic.

## Why it matters

Analysts spend their time hunting through transactions and policy documents, and auditors struggle to see who decided what. Models invent facts, leak card data, and act without permission. LedgerPilot lets the AI do the lookup and drafting while people keep the decisions:

- Every citation is checked against what the agent retrieved.
- No tool can move money; only the Java payments service can, after approval.
- Approvals are idempotent and rejected if the transaction changed since the proposal.
- Card numbers and emails are masked before they reach the model.
- Audit rows are hash-chained, and each AI decision is stored for replay.
- If the model fails, the agent falls back to a second model; a daily token budget caps cost.

## Tech stack

| Layer | Tech |
|---|---|
| Front end | React 19, TypeScript, Vite |
| Agent API | Python 3.12, FastAPI, server-sent events |
| Payments service | Java 21, Spring Boot |
| Database | Supabase Postgres, pgvector, full-text search |
| LLM | Groq `gpt-oss-120b`, fallback `gpt-oss-20b` |
| Embeddings | `bge-small`, run locally |
| Infra | Docker Compose |
