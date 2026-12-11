-- 0041_bloco1_nsu_ambiente_chave_unique.sql
-- Bloco 1: unicidade por chave (nfe_notes) + NSU por ambiente (nfe_sync_state).
begin;

-- 1.1 Unicidade por chave (NF-e recebida). Sem duplicatas no momento da aplicação.
create unique index if not exists uq_nfe_notes_company_chave
  on public.nfe_notes (company_id, chave)
  where chave is not null and btrim(chave) <> '';

-- 1.3 NSU por ambiente: troca PK de company_id para (company_id, ambiente).
do $$
begin
  if exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    where t.relname = 'nfe_sync_state' and c.conname = 'nfe_sync_state_pkey'
  ) then
    alter table public.nfe_sync_state drop constraint nfe_sync_state_pkey;
  end if;
end $$;

alter table public.nfe_sync_state
  add constraint nfe_sync_state_pkey primary key (company_id, ambiente);

commit;
