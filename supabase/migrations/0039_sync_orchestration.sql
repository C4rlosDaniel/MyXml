-- 0039_sync_orchestration.sql
-- Orquestração sequencial da busca automática por empresa/perfil + consentimento único.
begin;

create table if not exists public.document_sync_configs (
  id uuid primary key default gen_random_uuid(),
  owner_user_id uuid not null references public.profiles(id) on delete cascade,
  company_id uuid not null references public.companies(id) on delete cascade,
  enabled boolean not null default false,
  priority_order jsonb not null default '["nfe_recebida","nfce","nfe_emitida","nfse"]'::jsonb,
  next_type_index int not null default 0,
  next_run_at timestamptz null,
  cycle_started_at timestamptz null,
  last_cycle_completed_at timestamptz null,
  last_success_at timestamptz null,
  last_error text null,
  last_blocked_reason text null,
  consent_at timestamptz null,
  consent_version text null,
  consent_text text null,
  manifestacao_ciencia_auto boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (owner_user_id, company_id)
);

create index if not exists idx_sync_configs_due on public.document_sync_configs (enabled, next_run_at);
create index if not exists idx_sync_configs_company on public.document_sync_configs (company_id);

alter table public.document_sync_configs enable row level security;

drop policy if exists document_sync_configs_select on public.document_sync_configs;
create policy document_sync_configs_select on public.document_sync_configs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or owner_user_id = auth.uid()
    or exists (select 1 from public.company_members cm where cm.company_id = document_sync_configs.company_id and cm.user_id = auth.uid())
  );

grant select on public.document_sync_configs to authenticated;
grant select, insert, update, delete on public.document_sync_configs to service_role;

commit;
