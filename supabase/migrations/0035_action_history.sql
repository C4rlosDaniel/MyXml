-- Historico de acoes (auditoria de uso). Aditiva.
create table if not exists public.action_history (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  actor_user_id uuid null,
  actor_name text not null default 'Sistema',
  actor_email text null,
  actor_role text not null default 'sistema',
  gestor_responsavel_id uuid null,
  action_code text not null,
  action_label text not null,
  module text not null default 'sistema',
  target_type text null,
  target_id text null,
  target_name text null,
  company_id uuid null references public.companies(id) on delete set null,
  company_name text null,
  result text not null default 'sucesso',
  result_reason text null,
  origin text not null default 'manual',
  details jsonb null,
  ip_address text null
);

create index if not exists idx_action_history_created_at on public.action_history(created_at desc);
create index if not exists idx_action_history_actor on public.action_history(actor_user_id);
create index if not exists idx_action_history_gestor on public.action_history(gestor_responsavel_id);
create index if not exists idx_action_history_company on public.action_history(company_id);
create index if not exists idx_action_history_action on public.action_history(action_code);

alter table public.action_history enable row level security;

-- Sem policies para authenticated/anon: acesso somente via service_role (API).
revoke all on table public.action_history from anon, authenticated;
grant all on table public.action_history to service_role;
