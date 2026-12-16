begin;

drop index if exists public.idx_nfe_pendencias_reconsulta;
alter table public.nfe_pendencias
  drop constraint if exists nfe_pendencias_status_check;
alter table public.nfe_pendencias
  drop column if exists encerrada_at;
alter table public.nfe_pendencias
  drop column if exists status;

commit;
