-- Ordem pendente da busca automatica: aplicada apenas no proximo ciclo completo.
alter table if exists public.document_sync_configs
  add column if not exists pending_priority_order jsonb;
