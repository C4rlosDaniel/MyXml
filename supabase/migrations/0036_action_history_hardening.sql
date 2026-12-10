-- 0036: hardening histórico de ações (imutabilidade, índices, retenção)
-- Bloqueia UPDATE/DELETE por padrão. DELETE só com GUC app.action_history_allow_delete='on'.

create index if not exists idx_action_history_gestor_created_at
  on public.action_history(gestor_responsavel_id, created_at desc);
create index if not exists idx_action_history_actor_created_at
  on public.action_history(actor_user_id, created_at desc);

create or replace function public.action_history_block_mutation()
returns trigger
language plpgsql
as $$
declare
  allow_delete text;
begin
  if tg_op = 'DELETE' then
    allow_delete := current_setting('app.action_history_allow_delete', true);
    if allow_delete = 'on' then
      return old;
    end if;
    raise exception 'action_history is immutable (DELETE blocked)';
  end if;
  raise exception 'action_history is immutable (UPDATE blocked)';
end;
$$;

drop trigger if exists trg_action_history_immutable on public.action_history;
create trigger trg_action_history_immutable
before update or delete on public.action_history
for each row execute function public.action_history_block_mutation();

comment on table public.action_history is 'Histórico de ações imutável. Retenção alvo: 12 meses (rotina controlada).';
