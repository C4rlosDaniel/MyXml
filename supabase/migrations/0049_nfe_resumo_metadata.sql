-- 0049 - Preserva metadados de NF-e recebida quando a SEFAZ entrega apenas resNFe
begin;

alter table public.nfe_notes
  add column if not exists status_sefaz text,
  add column if not exists motivo_sefaz text,
  add column if not exists protocolo_sefaz text,
  add column if not exists contingencia_tipo text,
  add column if not exists xml_disponivel boolean not null default false;

alter table public.nfe_notes drop constraint if exists nfe_notes_situacao_check;
alter table public.nfe_notes add constraint nfe_notes_situacao_check
  check (situacao in ('autorizada', 'cancelada', 'denegada', 'pendente_xml'));

update public.nfe_notes
set xml_disponivel = (storage_path is not null),
    documento_nivel = coalesce(documento_nivel, 'completo')
where xml_disponivel = false;

create index if not exists idx_nfe_notes_company_emitida
  on public.nfe_notes (company_id, emitida_em desc);

commit;
