-- 0030_document_papeis_aba_down.sql
-- Rollback da migration 0030 (aditiva): remove papeis/aba do document_index.

begin;

drop trigger if exists trg_document_index_default_aba on public.document_index;
drop function if exists public.document_index_set_default_aba();

drop index if exists public.idx_doc_idx_company_aba;

alter table public.document_index
  drop constraint if exists document_index_aba_check;

alter table public.document_index
  drop column if exists aba;

alter table public.document_index
  drop column if exists papeis;

commit;
