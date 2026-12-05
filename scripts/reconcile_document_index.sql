-- scripts/reconcile_document_index.sql
-- READ-ONLY: reconciliação fonte x document_index.
-- Não altera dados.

-- 1) Contagem por tipo/empresa (fonte x índice) - deve bater 1:1
with fonte as (
  select company_id, 'nfce'::text as document_type, count(*)::bigint as qtd
  from public.notes
  where nullif(trim(coalesce(chave, '')), '') is not null
  group by company_id
  union all
  select company_id, 'nfe_recebida', count(*)
  from public.nfe_notes
  where nullif(trim(coalesce(chave, '')), '') is not null
  group by company_id
  union all
  select company_id, 'nfe_emitida', count(*)
  from public.nfe_emitidas_notes
  where nullif(trim(coalesce(chave, '')), '') is not null
  group by company_id
  union all
  select company_id, 'nfse', count(*)
  from public.nfse_notes
  where coalesce(nullif(trim(coalesce(chave, '')), ''), nsu::text) is not null
  group by company_id
),
indice as (
  select company_id, document_type, count(*)::bigint as qtd
  from public.document_index
  group by company_id, document_type
)
select
  coalesce(f.company_id, i.company_id) as company_id,
  coalesce(f.document_type, i.document_type) as document_type,
  coalesce(f.qtd, 0) as qtd_fonte,
  coalesce(i.qtd, 0) as qtd_indice,
  (coalesce(f.qtd, 0) - coalesce(i.qtd, 0)) as diff
from fonte f
full outer join indice i
  on i.company_id = f.company_id and i.document_type = f.document_type
order by 1, 2;

-- 2) Fonte sem índice
select 'notes' as source_table, n.company_id, 'nfce' as document_type, n.chave as document_key
from public.notes n
left join public.document_index di
  on di.company_id = n.company_id and di.document_type = 'nfce' and di.document_key = n.chave
where nullif(trim(coalesce(n.chave, '')), '') is not null and di.id is null;

select 'nfe_notes' as source_table, n.company_id, 'nfe_recebida' as document_type, n.chave as document_key
from public.nfe_notes n
left join public.document_index di
  on di.company_id = n.company_id and di.document_type = 'nfe_recebida' and di.document_key = n.chave
where nullif(trim(coalesce(n.chave, '')), '') is not null and di.id is null;

select 'nfe_emitidas_notes' as source_table, n.company_id, 'nfe_emitida' as document_type, n.chave as document_key
from public.nfe_emitidas_notes n
left join public.document_index di
  on di.company_id = n.company_id and di.document_type = 'nfe_emitida' and di.document_key = n.chave
where nullif(trim(coalesce(n.chave, '')), '') is not null and di.id is null;

select 'nfse_notes' as source_table, n.company_id, 'nfse' as document_type,
       coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text) as document_key
from public.nfse_notes n
left join public.document_index di
  on di.company_id = n.company_id and di.document_type = 'nfse'
 and di.document_key = coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text)
where coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text) is not null and di.id is null;

-- 3) Índice sem fonte (órfãos)
select di.source_table, di.company_id, di.document_type, di.document_key
from public.document_index di
left join public.notes n
  on di.source_table = 'notes' and n.company_id = di.company_id and n.chave = di.document_key
left join public.nfe_notes nr
  on di.source_table = 'nfe_notes' and nr.company_id = di.company_id and nr.chave = di.document_key
left join public.nfe_emitidas_notes ne
  on di.source_table = 'nfe_emitidas_notes' and ne.company_id = di.company_id and ne.chave = di.document_key
left join public.nfse_notes ns
  on di.source_table = 'nfse_notes' and ns.company_id = di.company_id
 and coalesce(nullif(trim(coalesce(ns.chave, '')), ''), ns.nsu::text) = di.document_key
where (di.source_table = 'notes' and n.id is null)
   or (di.source_table = 'nfe_notes' and nr.id is null)
   or (di.source_table = 'nfe_emitidas_notes' and ne.id is null)
   or (di.source_table = 'nfse_notes' and ns.id is null);

-- 4) Divergência amostral de campos principais (NFC-e)
select n.company_id, n.chave, n.valor as fonte_valor, di.valor as idx_valor,
       n.situacao as fonte_situacao, di.situacao as idx_situacao,
       n.emitida_em as fonte_emitida, di.emitida_em as idx_emitida,
       n.storage_path as fonte_storage, di.storage_path as idx_storage,
       n.created_at as fonte_created, di.imported_at as idx_imported
from public.notes n
join public.document_index di
  on di.company_id = n.company_id and di.document_type = 'nfce' and di.document_key = n.chave
where coalesce(n.valor,0) <> coalesce(di.valor,0)
   or n.situacao is distinct from di.situacao
   or n.emitida_em is distinct from di.emitida_em
   or n.storage_path is distinct from di.storage_path
   or n.created_at is distinct from di.imported_at
limit 100;
