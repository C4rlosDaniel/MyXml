-- 0030_document_papeis_aba.sql
-- Papeis NF-e (Emitida / Recebida / Transporte / Citada) + aba derivada no document_index.
-- Aditiva e reversivel (ver supabase/rollbacks/0030_document_papeis_aba_down.sql).
--
-- Observacoes:
-- - `aba` e NULL para tipos que nao sao NF-e (nfce/nfse) e nunca e presumida como
--   Transporte/Citada: o default de trigger usa apenas o papel base do document_type.
-- - O classificador dos runners (app/services/document_papeis.py) sobrescreve `aba`
--   e `papeis` quando o XML completo permite uma classificacao precisa.

begin;

alter table public.document_index
  add column if not exists papeis text[] not null default '{}'::text[],
  add column if not exists aba text;

-- Corrige instalacoes onde `papeis` tenha sido criada como text (idempotente).
do $$
declare
  tipo text;
begin
  select data_type into tipo
    from information_schema.columns
   where table_schema = 'public'
     and table_name = 'document_index'
     and column_name = 'papeis';
  if tipo is not null and tipo <> 'ARRAY' then
    alter table public.document_index alter column papeis drop default;
    alter table public.document_index
      alter column papeis type text[]
      using coalesce(nullif(btrim(papeis::text, '{}'), '')::text[], '{}'::text[]);
    alter table public.document_index alter column papeis set default '{}'::text[];
  end if;
end $$;

update public.document_index
   set aba = case document_type
              when 'nfe_emitida' then 'emitida'
              when 'nfe_recebida' then 'recebida'
              else null
            end
 where aba is null
   and document_type in ('nfe_emitida', 'nfe_recebida');

do $$
begin
  if not exists (
    select 1 from pg_constraint
     where conname = 'document_index_aba_check'
       and conrelid = 'public.document_index'::regclass
  ) then
    alter table public.document_index
      add constraint document_index_aba_check
      check (aba is null or aba in ('emitida', 'recebida', 'transporte', 'citada'));
  end if;
end $$;

-- Fallback para linhas criadas pelos triggers do document_index (que nao informam aba).
create or replace function public.document_index_set_default_aba()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  if new.aba is null then
    new.aba := case new.document_type
                 when 'nfe_emitida' then 'emitida'
                 when 'nfe_recebida' then 'recebida'
                 else null
               end;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_document_index_default_aba on public.document_index;
create trigger trg_document_index_default_aba
before insert on public.document_index
for each row execute function public.document_index_set_default_aba();

create index if not exists idx_doc_idx_company_aba
  on public.document_index (company_id, aba);

commit;
