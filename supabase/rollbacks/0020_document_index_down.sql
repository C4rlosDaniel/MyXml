-- 0020_document_index_down.sql
-- Reverte a migration 0020 (índice documental). NÃO remove extensão pg_trgm.

begin;

drop trigger if exists trg_document_index_notes on public.notes;
drop trigger if exists trg_document_index_nfe_notes on public.nfe_notes;
drop trigger if exists trg_document_index_nfe_emitidas on public.nfe_emitidas_notes;
drop trigger if exists trg_document_index_nfse_notes on public.nfse_notes;

drop function if exists public.document_index_sync_notes();
drop function if exists public.document_index_sync_nfe_notes();
drop function if exists public.document_index_sync_nfe_emitidas();
drop function if exists public.document_index_sync_nfse_notes();
drop function if exists public.document_index_upsert_row(uuid, text, text, uuid, text, text, text, timestamptz, timestamptz, numeric, text, text, text, text, text, text[], text[], text, text, text, text);
drop function if exists public.document_index_delete_row(uuid, text, text);
drop function if exists public.document_index_build_search_text(text, text, text, text, text, text);
drop function if exists public.document_index_digits(text);

drop table if exists public.document_index;

commit;
