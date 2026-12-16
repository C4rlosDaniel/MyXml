-- 0054: permite que a FK company_id (ON DELETE SET NULL) limpe apenas o
-- vínculo com a empresa excluída, preservando a imutabilidade do histórico.
create or replace function public.prevent_action_history_mutation()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'UPDATE' then
    -- A exclusão de uma empresa dispara ON DELETE SET NULL em company_id.
    -- Só liberamos esse caso; qualquer outra alteração continua bloqueada.
    if new.company_id is null
       and old.company_id is not null
       and (to_jsonb(new) - 'company_id') = (to_jsonb(old) - 'company_id') then
      return new;
    end if;
    raise exception 'action_history is immutable';
  end if;
  -- DELETE permitido (retenção/limpeza controlada por service_role)
  return old;
end;
$$;
