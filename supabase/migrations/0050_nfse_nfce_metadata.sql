-- 0050 - Metadados e pendências para NFS-e/NFC-e sem XML completo
begin;

alter table public.nfse_notes
  add column if not exists documento_nivel text not null default 'completo',
  add column if not exists xml_disponivel boolean not null default false,
  add column if not exists status_sefaz text,
  add column if not exists motivo_sefaz text,
  add column if not exists protocolo_sefaz text,
  add column if not exists contingencia_tipo text;

alter table public.nfse_notes drop constraint if exists nfse_notes_situacao_check;
alter table public.nfse_notes add constraint nfse_notes_situacao_check
  check (situacao in ('autorizada', 'cancelada', 'substituida', 'denegada', 'rejeitada', 'pendente_xml'));

update public.nfse_notes
set xml_disponivel = (storage_path is not null),
    documento_nivel = coalesce(documento_nivel, 'completo')
where xml_disponivel = false;

alter table public.notes
  add column if not exists documento_nivel text not null default 'completo',
  add column if not exists xml_disponivel boolean not null default false,
  add column if not exists status_sefaz text,
  add column if not exists motivo_sefaz text,
  add column if not exists protocolo_sefaz text,
  add column if not exists contingencia_tipo text;

alter table public.notes drop constraint if exists notes_situacao_check;
alter table public.notes add constraint notes_situacao_check
  check (situacao in ('rascunho', 'enviada', 'autorizada', 'rejeitada', 'cancelada', 'denegada', 'pendente_xml'));

update public.notes
set xml_disponivel = (storage_path is not null),
    documento_nivel = coalesce(documento_nivel, 'completo')
where xml_disponivel = false;

create index if not exists idx_nfse_notes_metadata
  on public.nfse_notes (company_id, documento_nivel, xml_disponivel);

create index if not exists idx_notes_metadata
  on public.notes (company_id, documento_nivel, xml_disponivel);

-- Mantém o read model document_index compatível com os novos estados sem
-- substituir os gatilhos existentes de indexação.
create or replace function public.document_index_sync_metadata_nfse()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
begin
  update public.document_index
     set documento_nivel = coalesce(new.documento_nivel, 'completo'),
         storage_path = new.storage_path,
         situacao = new.situacao,
         updated_at = now()
   where source_table = 'nfse_notes'
     and source_id = new.id;
  return new;
end;
$$;

drop trigger if exists trg_document_index_metadata_nfse on public.nfse_notes;
create trigger trg_document_index_metadata_nfse
after insert or update on public.nfse_notes
for each row execute function public.document_index_sync_metadata_nfse();

create or replace function public.document_index_sync_metadata_nfce()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
begin
  update public.document_index
     set documento_nivel = coalesce(new.documento_nivel, 'completo'),
         storage_path = new.storage_path,
         situacao = new.situacao,
         updated_at = now()
   where source_table = 'notes'
     and source_id = new.id;
  return new;
end;
$$;

drop trigger if exists trg_document_index_metadata_nfce on public.notes;
create trigger trg_document_index_metadata_nfce
after insert or update on public.notes
for each row execute function public.document_index_sync_metadata_nfce();

commit;
