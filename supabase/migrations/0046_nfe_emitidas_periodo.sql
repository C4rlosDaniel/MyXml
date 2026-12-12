-- NF-e emitida: busca por periodo.
-- A SEFAZ nao lista as NF-e emitidas pelo proprio CNPJ (distDFe retorna 641).
-- Por isso o periodo e aplicado sobre as notas ja importadas/consultadas e a
-- atualizacao reconsulta na SEFAZ apenas as chaves conhecidas do periodo.

alter table public.nfe_emitidas_runs
  add column if not exists modo text not null default 'por_chaves';

alter table public.nfe_emitidas_runs
  add column if not exists data_inicial date;

alter table public.nfe_emitidas_runs
  add column if not exists data_final date;

alter table public.nfe_emitidas_runs
  drop constraint if exists nfe_emitidas_runs_modo_check;

alter table public.nfe_emitidas_runs
  add constraint nfe_emitidas_runs_modo_check
  check (modo in ('por_chaves', 'por_periodo'));

create index if not exists idx_nfe_emitidas_notes_company_emitida
  on public.nfe_emitidas_notes (company_id, emitida_em desc);
