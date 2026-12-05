-- 0024_manifestacao_audit.sql
-- Manifestação do destinatário: auditoria/estado LOCAL. Sem transmissão SEFAZ.
-- Feature deve permanecer MANIFESTACAO_ENABLED=false até homologação/termos.
begin;

create table if not exists public.document_manifest_events (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  document_key text not null,
  event_type text not null check (event_type in ('210200','210210','210220','210240')),
  status text not null default 'pending' check (status in ('pending','sent','accepted','rejected','cancelled','dry_run')),
  justification text null,
  protocol text null,
  cstat text null,
  xml_storage_path text null,
  requested_by uuid null references public.profiles(id) on delete set null,
  requested_at timestamptz not null default now(),
  response_at timestamptz null,
  response_payload jsonb null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_manifest_events_company_key on public.document_manifest_events (company_id, document_key, requested_at desc);
create index if not exists idx_manifest_events_status on public.document_manifest_events (status, requested_at desc);

alter table public.document_manifest_events enable row level security;

drop policy if exists document_manifest_events_select on public.document_manifest_events;
create policy document_manifest_events_select on public.document_manifest_events
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (select 1 from public.company_members cm where cm.company_id = document_manifest_events.company_id and cm.user_id = auth.uid())
  );

grant select on public.document_manifest_events to authenticated;
grant select, insert, update, delete on public.document_manifest_events to service_role;

commit;
