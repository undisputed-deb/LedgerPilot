-- Hardening v2 (contracts/HARDENING.md). Idempotent; runs as one transaction.

-- Transaction versioning (optimistic locking)
alter table ledger.transactions add column if not exists version bigint not null default 1;

create or replace function ledger.bump_version() returns trigger language plpgsql set search_path = '' as $$
begin
  new.version := old.version + 1;
  return new;
end $$;
create or replace trigger transactions_version before update on ledger.transactions
  for each row execute function ledger.bump_version();

alter table ledger.proposals add column if not exists expected_txn_version bigint;

-- Hash-chained audit log
alter table ledger.audit_log add column if not exists prev_hash text;
alter table ledger.audit_log add column if not exists entry_hash text;

-- JSON array encoding keeps field boundaries unambiguous; timestamp is pinned to UTC so session settings don't matter.
create or replace function ledger.audit_hash(prev text, actor text, event text, detail jsonb, created_at timestamptz)
returns text language sql stable set search_path = '' as $$
  select encode(sha256(convert_to(jsonb_build_array(
    prev, actor, event, detail, to_char(created_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US')
  )::text, 'UTF8')), 'hex')
$$;

create or replace function ledger.audit_chain() returns trigger language plpgsql set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext('ledger.audit_log'));
  -- id is re-drawn under the lock so that id order == chain order (the column default ran before the lock).
  new.id := nextval('ledger.audit_log_id_seq');
  new.prev_hash := coalesce((select a.entry_hash from ledger.audit_log a order by a.id desc limit 1), 'GENESIS');
  new.entry_hash := ledger.audit_hash(new.prev_hash, new.actor, new.event, new.detail, new.created_at);
  return new;
end $$;
create or replace trigger audit_log_chain before insert on ledger.audit_log
  for each row execute function ledger.audit_chain();

-- Backfill pre-chain rows only; already-hashed rows are never rewritten (that would hide tampering).
do $$
declare
  r ledger.audit_log;
  prev text := 'GENESIS';
begin
  for r in select * from ledger.audit_log order by id loop
    if r.entry_hash is null then
      r.entry_hash := ledger.audit_hash(prev, r.actor, r.event, r.detail, r.created_at);
      update ledger.audit_log set prev_hash = prev, entry_hash = r.entry_hash where id = r.id;
    end if;
    prev := r.entry_hash;
  end loop;
end $$;

-- Immutable decision snapshots
create table if not exists ledger.decision_snapshots (
  id uuid primary key default gen_random_uuid(),
  proposal_id uuid,
  user_id text,
  prompt_hash text,
  system_prompt_version text,
  model_id text,
  retrieved_chunks jsonb,
  policy_version_hash text,
  guardrails_passed jsonb,
  created_at timestamptz default now()
);

create or replace function ledger.block_change() returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception '% is append-only', tg_table_name;
end $$;
create or replace trigger decision_snapshots_immutable before update or delete or truncate on ledger.decision_snapshots
  for each statement execute function ledger.block_change();

-- Per-user daily token budget
create table if not exists ledger.token_usage (
  user_id text not null,
  window_date date not null,
  tokens_used bigint not null default 0,
  estimated_cost_usd numeric(12,6) not null default 0,
  primary key (user_id, window_date)
);

alter table ledger.decision_snapshots enable row level security;
alter table ledger.token_usage enable row level security;
revoke all on all tables in schema ledger from anon, authenticated;
revoke all on all functions in schema ledger from public, anon, authenticated;
