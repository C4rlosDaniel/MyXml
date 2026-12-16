-- Rollback de 0054: volta a bloquear qualquer UPDATE em action_history.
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
