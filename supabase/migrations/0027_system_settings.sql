-- 0027_system_settings.sql
-- Configurações do sistema editáveis pela UI (sem segredos).
begin;

create table if not exists public.system_settings (
  key text primary key,
  value jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id)
);

alter table public.system_settings enable row level security;

drop policy if exists system_settings_select on public.system_settings;
create policy system_settings_select on public.system_settings
  for select to authenticated
  using (public.current_role() = 'admin');

drop policy if exists system_settings_write on public.system_settings;
create policy system_settings_write on public.system_settings
  for all to authenticated
  using (public.current_role() = 'admin')
  with check (public.current_role() = 'admin');

grant select on public.system_settings to authenticated;
grant select, insert, update, delete on public.system_settings to service_role;

insert into public.system_settings (key, value)
values
  ('automation', '{"sefaz_throttle_enabled": false, "auto_sync_enabled": false, "manifestacao_enabled": false}'::jsonb)
on conflict (key) do nothing;

commit;
