-- 0021_document_sync_state.sql
-- Estado de sincronização "full" por empresa/tipo de documento.
-- NSU continua em nfe_sync_state/nfse_sync_state (fonte de verdade de cursor).
-- Esta tabela guarda apenas estado de última sync completa/execução relevante.

begin;

create table if not exists public.document_sync_state (
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null
    check (document_type in ('nfce', 'nfe_recebida', 'nfe_emitida', 'nfse')),
  last_full_sync_at timestamptz null,
  last_full_sync_status text not null default 'nunca'
    check (last_full_sync_status in ('nunca', 'em_andamento', 'concluido', 'com_erros', 'falhou', 'interrompido', 'desconhecido')),
  last_full_sync_run_id uuid null,
  last_full_sync_result jsonb null,
  updated_at timestamptz not null default now(),
  primary key (company_id, document_type)
);

create index if not exists idx_document_sync_state_status
  on public.document_sync_state (document_type, last_full_sync_status, updated_at desc);

alter table public.document_sync_state enable row level security;

drop policy if exists document_sync_state_select on public.document_sync_state;
create policy document_sync_state_select on public.document_sync_state
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = document_sync_state.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.document_sync_state to authenticated;
grant select, insert, update, delete on public.document_sync_state to service_role;

-- Cursor NSU: max_nsu onde faltar (additive, sem duplicar ultimo_nsu).
alter table public.nfe_sync_state add column if not exists max_nsu bigint null;
alter table public.nfse_sync_state add column if not exists max_nsu bigint null;

-- Semeadura conservadora: uma linha por company/tipo.
insert into public.document_sync_state (company_id, document_type, last_full_sync_status)
select c.id, t.document_type, 'nunca'
from public.companies c
cross join (values ('nfce'), ('nfe_recebida'), ('nfe_emitida'), ('nfse')) as t(document_type)
on conflict (company_id, document_type) do nothing;

-- NFC-e: último run conhecido (download_runs).
with last_run as (
  select distinct on (company_id)
    company_id, id, status, finished_at, started_at, baixadas, ja_existiam, erros, mensagem
  from public.download_runs
  order by company_id, coalesce(finished_at, started_at) desc, started_at desc
)
update public.document_sync_state s
set last_full_sync_at = coalesce(lr.finished_at, lr.started_at),
    last_full_sync_status = case
      when lr.status in ('concluido','com_erros','falhou','interrompido') then lr.status
      when lr.status = 'executando' then 'em_andamento'
      else 'desconhecido'
    end,
    last_full_sync_run_id = lr.id,
    last_full_sync_result = jsonb_build_object(
      'source', 'download_runs',
      'status_original', lr.status,
      'baixadas', lr.baixadas,
      'ja_existiam', lr.ja_existiam,
      'erros', lr.erros,
      'mensagem', lr.mensagem
    ),
    updated_at = now()
from last_run lr
where s.company_id = lr.company_id and s.document_type = 'nfce';

-- NF-e recebida: último run conhecido (nfe_download_runs).
with last_run as (
  select distinct on (company_id)
    company_id, id, status, finished_at, started_at, baixadas, ja_existiam, erros, mensagem, nsu_ini, nsu_fim
  from public.nfe_download_runs
  order by company_id, coalesce(finished_at, started_at) desc, started_at desc
)
update public.document_sync_state s
set last_full_sync_at = coalesce(lr.finished_at, lr.started_at),
    last_full_sync_status = case
      when lr.status in ('concluido','com_erros','falhou','interrompido') then lr.status
      when lr.status = 'executando' then 'em_andamento'
      else 'desconhecido'
    end,
    last_full_sync_run_id = lr.id,
    last_full_sync_result = jsonb_build_object(
      'source', 'nfe_download_runs',
      'status_original', lr.status,
      'baixadas', lr.baixadas,
      'ja_existiam', lr.ja_existiam,
      'erros', lr.erros,
      'nsu_ini', lr.nsu_ini,
      'nsu_fim', lr.nsu_fim,
      'mensagem', lr.mensagem
    ),
    updated_at = now()
from last_run lr
where s.company_id = lr.company_id and s.document_type = 'nfe_recebida';

-- NF-e recebida: se existe cursor NSU mas não há run semeado, marca como desconhecido (fato: já houve sync).
update public.document_sync_state s
set last_full_sync_status = case when s.last_full_sync_status = 'nunca' then 'desconhecido' else s.last_full_sync_status end,
    last_full_sync_at = coalesce(s.last_full_sync_at, ns.updated_at),
    last_full_sync_result = coalesce(s.last_full_sync_result, '{}'::jsonb) || jsonb_build_object(
      'source_nsu', 'nfe_sync_state',
      'ultimo_nsu', ns.ultimo_nsu,
      'max_nsu', ns.max_nsu
    ),
    updated_at = now()
from public.nfe_sync_state ns
where ns.company_id = s.company_id
  and s.document_type = 'nfe_recebida'
  and (ns.ultimo_nsu > 0 or ns.max_nsu is not null);

-- NFS-e: último run conhecido.
with last_run as (
  select distinct on (company_id)
    company_id, id, status, finished_at, started_at, baixadas, ja_existiam, erros, mensagem, nsu_ini, nsu_fim
  from public.nfse_download_runs
  order by company_id, coalesce(finished_at, started_at) desc, started_at desc
)
update public.document_sync_state s
set last_full_sync_at = coalesce(lr.finished_at, lr.started_at),
    last_full_sync_status = case
      when lr.status in ('concluido','com_erros','falhou','interrompido') then lr.status
      when lr.status = 'executando' then 'em_andamento'
      else 'desconhecido'
    end,
    last_full_sync_run_id = lr.id,
    last_full_sync_result = jsonb_build_object(
      'source', 'nfse_download_runs',
      'status_original', lr.status,
      'baixadas', lr.baixadas,
      'ja_existiam', lr.ja_existiam,
      'erros', lr.erros,
      'nsu_ini', lr.nsu_ini,
      'nsu_fim', lr.nsu_fim,
      'mensagem', lr.mensagem
    ),
    updated_at = now()
from last_run lr
where s.company_id = lr.company_id and s.document_type = 'nfse';

-- NFS-e: cursor existente sem run.
update public.document_sync_state s
set last_full_sync_status = case when s.last_full_sync_status = 'nunca' then 'desconhecido' else s.last_full_sync_status end,
    last_full_sync_at = coalesce(s.last_full_sync_at, ns.updated_at),
    last_full_sync_result = coalesce(s.last_full_sync_result, '{}'::jsonb) || jsonb_build_object(
      'source_nsu', 'nfse_sync_state',
      'ultimo_nsu', ns.ultimo_nsu,
      'max_nsu', ns.max_nsu
    ),
    updated_at = now()
from public.nfse_sync_state ns
where ns.company_id = s.company_id
  and s.document_type = 'nfse'
  and (ns.ultimo_nsu > 0 or ns.max_nsu is not null);

-- NF-e emitida: último run conhecido.
with last_run as (
  select distinct on (company_id)
    company_id, id, status, finished_at, started_at, consultadas, ja_existiam, erros, mensagem, total
  from public.nfe_emitidas_runs
  order by company_id, coalesce(finished_at, started_at) desc, started_at desc
)
update public.document_sync_state s
set last_full_sync_at = coalesce(lr.finished_at, lr.started_at),
    last_full_sync_status = case
      when lr.status in ('concluido','com_erros','falhou','interrompido') then lr.status
      when lr.status = 'executando' then 'em_andamento'
      else 'desconhecido'
    end,
    last_full_sync_run_id = lr.id,
    last_full_sync_result = jsonb_build_object(
      'source', 'nfe_emitidas_runs',
      'status_original', lr.status,
      'consultadas', lr.consultadas,
      'total', lr.total,
      'ja_existiam', lr.ja_existiam,
      'erros', lr.erros,
      'mensagem', lr.mensagem
    ),
    updated_at = now()
from last_run lr
where s.company_id = lr.company_id and s.document_type = 'nfe_emitida';

commit;
