-- 0042_nfe_quarentena.sql
-- Bloco 2: quarentena de XML NF-e inválido.
begin;

create table if not exists public.nfe_xml_quarentena (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null default 'nfe_recebida',
  chave text null,
  origem text null,
  motivo text not null,
  xml_hash text null,
  storage_path text null,
  detalhes jsonb null,
  created_at timestamptz not null default now()
);

create index if not exists idx_nfe_xml_quarentena_company on public.nfe_xml_quarentena (company_id, created_at desc);
create index if not exists idx_nfe_xml_quarentena_chave on public.nfe_xml_quarentena (company_id, chave);

alter table public.nfe_xml_quarentena enable row level security;

drop policy if exists nfe_xml_quarentena_select on public.nfe_xml_quarentena;
create policy nfe_xml_quarentena_select on public.nfe_xml_quarentena
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (select 1 from public.company_members cm where cm.company_id = nfe_xml_quarentena.company_id and cm.user_id = auth.uid())
  );

grant select on public.nfe_xml_quarentena to authenticated;
grant select, insert, update, delete on public.nfe_xml_quarentena to service_role;

commit;
