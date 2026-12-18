-- Mirrors supabase/migrations/20260101000000_ledger_schema.sql (no pgvector/doc_chunks); hardening.sql is a verbatim copy of 20260101000200.
create role anon; create role authenticated;
create schema ledger;
create table ledger.transactions(id text primary key, customer_id text not null, amount_cents bigint not null check (amount_cents > 0),
  currency text not null, merchant text not null, status text not null check (status in ('approved','declined','held','released','refunded')),
  decline_reason text, risk_score int not null check (risk_score between 0 and 100), created_at timestamptz not null default now());
create table ledger.proposals(id uuid primary key default gen_random_uuid(), txn_id text);
create table ledger.audit_log(id bigserial primary key, actor text not null, event text not null,
  detail jsonb not null default '{}'::jsonb, created_at timestamptz not null default now());
create table ledger.idempotency_keys(key text primary key, txn_id text not null, action text not null,
  response jsonb not null, created_at timestamptz not null default now());
insert into ledger.transactions(id,customer_id,amount_cents,currency,merchant,status,decline_reason,risk_score) values
 ('TXN-1001','C1',5000,'USD','Acme','declined','risk',90),
 ('TXN-1002','C2',7000,'USD','Bolt','held',null,70),
 ('TXN-1003','C3',9000,'USD','Cora','approved',null,10),
 ('TXN-1004','C4',1000,'USD','Dune','held',null,65),
 ('TXN-1005','C5',1000,'USD','Echo','held',null,86),
 ('TXN-1006','C6',1000,'USD','Fern','held',null,85),
 ('TXN-1007','C7',1000,'USD','Gale','held',null,60),
 ('TXN-1008','C8',1000,'USD','Hale','approved',null,90);
