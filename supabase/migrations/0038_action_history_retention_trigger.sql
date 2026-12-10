create or replace function public.prevent_action_history_mutation()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'UPDATE' then
    raise exception 'action_history is immutable';
  end if;
  -- DELETE permitido (retenção/limpeza controlada por service_role)
  return old;
end;
$$;

drop trigger if exists trg_action_history_immutable on public.action_history;
create trigger trg_action_history_immutable
before update or delete on public.action_history
for each row execute function public.prevent_action_history_mutation();
