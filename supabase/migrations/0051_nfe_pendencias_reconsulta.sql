-- 0051_nfe_pendencias_reconsulta.sql
-- Agenda controlada para reconsulta de NF-e recebida após ciência/pendência.
begin;

alter table public.nfe_pendencias
  add column if not exists status text not null default 'pendente';

alter table public.nfe_pendencias
  add column if not exists encerrada_at timestamptz null;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'nfe_pendencias_status_check'
  ) then
    alter table public.nfe_pendencias
      add constraint nfe_pendencias_status_check
      check (status in ('pendente', 'resolvida', 'encerrada'));
  end if;
end $$;

update public.nfe_pendencias
set status = case
  when resolvido_at is not null then 'resolvida'
  else 'pendente'
end
where status is null
   or status not in ('pendente', 'resolvida', 'encerrada');

create index if not exists idx_nfe_pendencias_reconsulta
  on public.nfe_pendencias (status, next_retry_at, updated_at);

commit;
