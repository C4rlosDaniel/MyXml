begin;

alter table public.nfe_notes drop constraint if exists nfe_notes_situacao_check;
alter table public.nfe_notes add constraint nfe_notes_situacao_check
  check (situacao in ('autorizada', 'cancelada', 'denegada'));

alter table public.nfe_notes
  drop column if exists status_sefaz,
  drop column if exists motivo_sefaz,
  drop column if exists protocolo_sefaz,
  drop column if exists contingencia_tipo,
  drop column if exists xml_disponivel;

drop index if exists public.idx_nfe_notes_company_emitida;

commit;
