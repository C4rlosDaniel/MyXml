-- 0023_sync_schedule_queue.sql
-- Agendamento e fila de sincronização (Fase 5). Sem cron externo; worker consome fila.
begin;

create table if not exists public.document_sync_schedules (
  id uuid primary key default gen_random_uuid(),
  company_id uuid null references public.companies(id) on delete cascade,
  owner_user_id uuid null references public.profiles(id) on delete set null,
  scope text not null default 'company' check (scope in ('company','all_my_companies')),
  document_type text not null check (document_type in ('nfce','nfe_recebida','nfe_emitida','nfse')),
  mode text not null default 'completa' check (mode in ('completa','resumo')),
  enabled boolean not null default true,
  run_at_time time not null default '06:00',
  timezone text not null default 'America/Sao_Paulo',
  last_enqueued_for_date date null,
  last_run_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint document_sync_schedules_scope_company_ck check (
    (scope = 'company' and company_id is not null) or
    (scope = 'all_my_companies' and company_id is null)
  )
);

create index if not exists idx_sync_schedules_enabled on public.document_sync_schedules (enabled, run_at_time);
create index if not exists idx_sync_schedules_company on public.document_sync_schedules (company_id);

create table if not exists public.document_sync_jobs (
  id uuid primary key default gen_random_uuid(),
  schedule_id uuid null references public.document_sync_schedules(id) on delete set null,
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null check (document_type in ('nfce','nfe_recebida','nfe_emitida','nfse')),
  mode text not null default 'completa' check (mode in ('completa','resumo')),
  status text not null default 'queued' check (status in ('queued','running','completed','failed','cancelled')),
  requested_by uuid null references public.profiles(id) on delete set null,
  reason text null,
  attempts int not null default 0,
  max_attempts int not null default 3,
  lock_key text null,
  started_at timestamptz null,
  finished_at timestamptz null,
  error_message text null,
  result jsonb null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_sync_jobs_status_created on public.document_sync_jobs (status, created_at);
create index if not exists idx_sync_jobs_company on public.document_sync_jobs (company_id, created_at desc);
-- evita dois jobs em execução para mesma empresa/tipo
create unique index if not exists uq_sync_jobs_running_company_type
  on public.document_sync_jobs (company_id, document_type)
  where status = 'running';

alter table public.document_sync_schedules enable row level security;
alter table public.document_sync_jobs enable row level security;

drop policy if exists document_sync_schedules_select on public.document_sync_schedules;
create policy document_sync_schedules_select on public.document_sync_schedules
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or (company_id is not null and exists (select 1 from public.company_members cm where cm.company_id = document_sync_schedules.company_id and cm.user_id = auth.uid()))
    or (scope = 'all_my_companies' and owner_user_id = auth.uid())
  );

drop policy if exists document_sync_jobs_select on public.document_sync_jobs;
create policy document_sync_jobs_select on public.document_sync_jobs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (select 1 from public.company_members cm where cm.company_id = document_sync_jobs.company_id and cm.user_id = auth.uid())
  );

grant select on public.document_sync_schedules, public.document_sync_jobs to authenticated;
grant select, insert, update, delete on public.document_sync_schedules, public.document_sync_jobs to service_role;

commit;
