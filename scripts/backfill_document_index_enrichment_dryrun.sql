-- scripts/backfill_document_index_enrichment_dryrun.sql
-- READ-ONLY: relatório do que ainda falta enriquecer no document_index.
-- Não altera dados. Enriquecimento real depende de XML no Storage (job/script separado).

-- 1) Resumo por tipo
select
  document_type,
  count(*)::int as total,
  count(*) filter (where emitente_nome is null or btrim(emitente_nome) = '')::int as sem_emitente_nome,
  count(*) filter (where destinatario_nome is null or btrim(destinatario_nome) = '')::int as sem_destinatario_nome,
  count(*) filter (where coalesce(array_length(cfops,1),0) = 0)::int as sem_cfops,
  count(*) filter (where finalidade is null or btrim(finalidade) = '')::int as sem_finalidade,
  count(*) filter (where origem is null or btrim(origem) = '')::int as sem_origem,
  count(*) filter (where documento_nivel = 'resumo')::int as resumo,
  count(*) filter (where xml_disponivel is false)::int as sem_xml
from public.document_index
group by document_type
order by document_type;

-- 2) Candidatos a backfill (tem XML mas falta enriquecimento)
select company_id, document_type, document_key, source_table, storage_path
from public.document_index
where xml_disponivel is true
  and (
    (emitente_nome is null or btrim(emitente_nome) = '')
    or (destinatario_nome is null or btrim(destinatario_nome) = '')
    or (coalesce(array_length(cfops,1),0) = 0)
    or (origem is null or btrim(origem) = '')
  )
order by document_type, company_id, emitida_em desc
limit 500;
