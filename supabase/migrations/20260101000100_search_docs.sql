-- Hybrid search: reciprocal rank fusion (k=60) of vector cosine rank and full-text rank.
create or replace function ledger.search_docs(
  query_text text,
  query_embedding extensions.vector(384),
  match_count int default 5
) returns table(id text, title text, content text, score float)
language sql stable
set search_path = ledger, extensions, pg_temp
as $$
  with q as (
    -- OR the words so a natural-language question still hits; ranking sorts it out.
    select to_tsquery('english', nullif(regexp_replace(trim(regexp_replace(lower(query_text), '[^a-z0-9]+', ' ', 'g')), '\s+', ' | ', 'g'), '')) as tsq
  ),
  vec as (
    select d.id, row_number() over (order by d.embedding <=> query_embedding) as r
    from doc_chunks d order by d.embedding <=> query_embedding limit match_count * 4
  ),
  fts as (
    select d.id, row_number() over (order by ts_rank_cd(d.tsv, q.tsq) desc) as r
    from doc_chunks d, q where d.tsv @@ q.tsq limit match_count * 4
  ),
  fused as (
    select coalesce(vec.id, fts.id) as id,
           coalesce(1.0 / (60 + vec.r), 0) + coalesce(1.0 / (60 + fts.r), 0) as score
    from vec full join fts on vec.id = fts.id
  )
  select d.id, d.title, d.content, f.score::float
  from fused f join doc_chunks d on d.id = f.id
  order by f.score desc, d.id
  limit match_count;
$$;
revoke all on function ledger.search_docs(text, extensions.vector, int) from public, anon, authenticated;
