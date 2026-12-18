-- LedgerPilot schema. Backend-only: RLS on, no policies, anon/authenticated revoked.
create extension if not exists vector with schema extensions;
create schema if not exists ledger;
revoke all on schema ledger from anon, authenticated;

create table if not exists ledger.transactions (
  id text primary key,
  customer_id text not null,
  amount_cents bigint not null check (amount_cents > 0),
  currency text not null,
  merchant text not null,
  status text not null check (status in ('approved','declined','held','released','refunded')),
  decline_reason text,
  risk_score int not null check (risk_score between 0 and 100),
  created_at timestamptz not null default now()
);
create index if not exists transactions_status_idx on ledger.transactions (status);

create table if not exists ledger.doc_chunks (
  id text primary key,
  doc text not null,
  title text not null,
  content text not null,
  embedding extensions.vector(384) not null,
  tsv tsvector generated always as (to_tsvector('english', title || ' ' || content)) stored
);
create index if not exists doc_chunks_tsv_idx on ledger.doc_chunks using gin (tsv);
-- ponytail: no ANN index, seq scan is fine at ~25 chunks; add hnsw past a few thousand.

create table if not exists ledger.proposals (
  id uuid primary key default gen_random_uuid(),
  action text not null check (action in ('release_hold','refund')),
  txn_id text not null references ledger.transactions(id),
  reason text not null,
  status text not null default 'pending' check (status in ('pending','executed','rejected','failed')),
  requested_by text not null,
  decided_by text,
  result text,
  created_at timestamptz not null default now(),
  decided_at timestamptz
);
create index if not exists proposals_status_idx on ledger.proposals (status, created_at desc);

create table if not exists ledger.audit_log (
  id bigserial primary key,
  actor text not null,
  event text not null,
  detail jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

-- Named in the shared contract; owned by payments service, created here so it exists on a fresh DB.
create table if not exists ledger.idempotency_keys (
  key text primary key,
  txn_id text not null,
  action text not null,
  response jsonb not null,
  created_at timestamptz not null default now()
);

alter table ledger.transactions enable row level security;
alter table ledger.doc_chunks enable row level security;
alter table ledger.proposals enable row level security;
alter table ledger.audit_log enable row level security;
alter table ledger.idempotency_keys enable row level security;
revoke all on all tables in schema ledger from anon, authenticated;
revoke all on all sequences in schema ledger from anon, authenticated;
