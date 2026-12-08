-- scripts/backfill_document_index_enrichment_dryrun.sql
-- READ-ONLY: relatório do que ainda falta enriquecer no document_index.
-- Não altera dados. Enriquecimento real depende de XML no Storage (script Python).
-- Requer a migration 0031 para as colunas de filtro avançado.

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
  count(*) filter (where xml_disponivel is false)::int as sem_xml,
  count(*) filter (where autorizada_em is null)::int as sem_autorizada_em,
  count(*) filter (where coalesce(array_length(formas_pagamento,1),0) = 0)::int as sem_forma_pagamento,
  count(*) filter (where competencia is null)::int as sem_competencia,
  count(*) filter (where municipio_incidencia is null or btrim(municipio_incidencia) = '')::int as sem_municipio,
  count(*) filter (where codigo_servico is null or btrim(codigo_servico) = '')::int as sem_codigo_servico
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
    or (document_type = 'nfce' and (coalesce(array_length(formas_pagamento,1),0) = 0 or autorizada_em is null))
    or (document_type = 'nfse' and (competencia is null or municipio_incidencia is null or codigo_servico is null))
  )
order by document_type, company_id, emitida_em desc
limit 500;
