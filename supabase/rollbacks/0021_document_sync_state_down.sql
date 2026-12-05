-- 0021_document_sync_state_down.sql
-- Reverte 0021 (estado de sync por documento). Remove tabela e colunas max_nsu adicionadas.

begin;

drop table if exists public.document_sync_state;

alter table public.nfe_sync_state drop column if exists max_nsu;
alter table public.nfse_sync_state drop column if exists max_nsu;

commit;
