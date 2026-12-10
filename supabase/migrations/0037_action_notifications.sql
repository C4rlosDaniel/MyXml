create table if not exists public.action_notifications (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  action_history_id uuid not null references public.action_history(id) on delete cascade,
  user_id uuid not null,
  read_at timestamptz null,
  unique (action_history_id, user_id)
);

create index if not exists idx_action_notifications_user_created
  on public.action_notifications(user_id, created_at desc);
create index if not exists idx_action_notifications_user_unread
  on public.action_notifications(user_id) where read_at is null;

alter table public.action_notifications enable row level security;
revoke all on table public.action_notifications from anon, authenticated;
grant all on table public.action_notifications to service_role;
