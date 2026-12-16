begin;

drop trigger if exists trg_document_index_metadata_nfse on public.nfse_notes;
drop trigger if exists trg_document_index_metadata_nfce on public.notes;
drop function if exists public.document_index_sync_metadata_nfse();
drop function if exists public.document_index_sync_metadata_nfce();

alter table public.nfse_notes drop constraint if exists nfse_notes_situacao_check;
alter table public.nfse_notes add constraint nfse_notes_situacao_check
  check (situacao in ('autorizada', 'cancelada'));

alter table public.notes drop constraint if exists notes_situacao_check;
alter table public.notes add constraint notes_situacao_check
  check (situacao in ('rascunho', 'enviada', 'autorizada', 'rejeitada', 'cancelada'));

alter table public.nfse_notes
  drop column if exists documento_nivel,
  drop column if exists xml_disponivel,
  drop column if exists status_sefaz,
  drop column if exists motivo_sefaz,
  drop column if exists protocolo_sefaz,
  drop column if exists contingencia_tipo;

alter table public.notes
  drop column if exists documento_nivel,
  drop column if exists xml_disponivel,
  drop column if exists status_sefaz,
  drop column if exists motivo_sefaz,
  drop column if exists protocolo_sefaz,
  drop column if exists contingencia_tipo;

drop index if exists public.idx_nfse_notes_metadata;
drop index if exists public.idx_notes_metadata;

commit;
