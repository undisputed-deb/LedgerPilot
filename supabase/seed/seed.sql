-- Synthetic data only. Idempotent: reseed resets transactions to initial state.
insert into ledger.transactions (id, customer_id, amount_cents, currency, merchant, status, decline_reason, risk_score, created_at) values
('TXN-1001','CUS-201',  125000,'USD','Northwind Electronics','declined','High risk score: card-not-present, new device, shipping/billing mismatch',91,'2026-12-01 09:12:00+00'),
('TXN-1002','CUS-202',  489900,'USD','Atlas Jewelers','held',null,78,'2026-12-01 10:03:00+00'),
('TXN-1003','CUS-203',   8450,'USD','Bluebird Coffee Roasters','approved',null,6,'2026-12-01 11:30:00+00'),
('TXN-1004','CUS-204',  215000,'USD','Meridian Travel','held',null,72,'2026-12-02 08:45:00+00'),
('TXN-1005','CUS-205',   2999,'USD','StreamBox Subscriptions','approved',null,11,'2026-12-02 09:20:00+00'),
('TXN-1006','CUS-206',   54200,'EUR','Berlin Bike Works','approved',null,24,'2026-12-02 13:05:00+00'),
('TXN-1007','CUS-207',   99900,'USD','QuickCash Exchange','declined','Merchant category blocked: money transfer',66,'2026-12-03 07:55:00+00'),
('TXN-1008','CUS-208',    1800,'USD','City Parking','approved',null,3,'2026-12-03 08:10:00+00'),
('TXN-1009','CUS-209',  310000,'USD','Orbit Furniture','released',null,58,'2026-12-03 12:40:00+00'),
('TXN-1010','CUS-210',   15075,'GBP','Thames Books','refunded',null,9,'2026-12-04 10:15:00+00'),
('TXN-1011','CUS-211',   72500,'USD','Pioneer Outdoor Gear','approved',null,31,'2026-12-04 14:22:00+00'),
('TXN-1012','CUS-212',  450000,'USD','Crestline Auto Parts','declined','Insufficient funds',22,'2026-12-05 09:01:00+00'),
('TXN-1013','CUS-213',   12900,'USD','Harbor Pharmacy','approved',null,8,'2026-12-05 11:47:00+00'),
('TXN-1014','CUS-214',  185000,'USD','Skyline Hotels','held',null,69,'2026-12-06 16:30:00+00'),
('TXN-1015','CUS-215',    6400,'USD','Green Grocer','approved',null,4,'2026-12-06 17:05:00+00')
on conflict (id) do update set customer_id=excluded.customer_id, amount_cents=excluded.amount_cents,
  currency=excluded.currency, merchant=excluded.merchant, status=excluded.status,
  decline_reason=excluded.decline_reason, risk_score=excluded.risk_score, created_at=excluded.created_at
-- skip unchanged rows: a no-op update would bump `version` and stale pending proposals
where (transactions.customer_id, transactions.amount_cents, transactions.currency, transactions.merchant,
       transactions.status, transactions.decline_reason, transactions.risk_score, transactions.created_at)
  is distinct from (excluded.customer_id, excluded.amount_cents, excluded.currency, excluded.merchant,
       excluded.status, excluded.decline_reason, excluded.risk_score, excluded.created_at);
