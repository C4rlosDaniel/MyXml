-- Módulo NF-e recebida (Ambiente Nacional) — somente download/consulta.
-- Estrutura espelha o fluxo de NFS-e/NFC-e: jobs, notas e último NSU por empresa.

create table if not exists public.nfe_notes (
  id                uuid primary key default gen_random_uuid(),
  company_id        uuid not null references public.companies(id) on delete cascade,
  nsu               bigint not null,
  chave             text not null,
  numero            text,
  serie             text,
  emitida_em        timestamptz,
  valor             numeric(14, 2) not null default 0,
  situacao          text not null default 'autorizada'
                      check (situacao in ('autorizada', 'cancelada')),
  emitente_cnpj     text,
  destinatario_cnpj text,
  storage_path      text,
  eventos           text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  unique (company_id, nsu)
);

create table if not exists public.nfe_download_runs (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references public.companies(id) on delete cascade,
  user_id       uuid references public.profiles(id) on delete set null,
  status        text not null default 'executando'
                   check (status in ('executando', 'concluido', 'com_erros', 'falhou', 'interrompido')),
  nsu_ini       bigint not null default 0,
  nsu_fim       bigint not null default 0,
  baixadas      integer not null default 0,
  ja_existiam   integer not null default 0,
  erros         integer not null default 0,
  progresso     integer not null default 0,
  mensagem      text,
  log           text,
  started_at    timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  finished_at   timestamptz
);

create table if not exists public.nfe_sync_state (
  company_id   uuid primary key references public.companies(id) on delete cascade,
  ultimo_nsu   bigint not null default 0,
  updated_at   timestamptz not null default now()
);

create index if not exists idx_nfe_notes_company on public.nfe_notes (company_id);
create index if not exists idx_nfe_notes_chave on public.nfe_notes (company_id, chave);
create index if not exists idx_nfe_runs_company on public.nfe_download_runs (company_id);
create index if not exists idx_nfe_runs_retomada
  on public.nfe_download_runs (company_id, status, atualizado_em);

alter table public.nfe_notes          enable row level security;
alter table public.nfe_download_runs  enable row level security;
alter table public.nfe_sync_state     enable row level security;

-- Leitura para admin/membros da empresa; escrita apenas pela API (service role).
drop policy if exists nfe_notes_select on public.nfe_notes;
create policy nfe_notes_select on public.nfe_notes
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_notes.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists nfe_runs_select on public.nfe_download_runs;
create policy nfe_runs_select on public.nfe_download_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or user_id = auth.uid()
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_download_runs.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.nfe_notes, public.nfe_download_runs, public.nfe_sync_state
  to authenticated;
grant select, insert, update, delete on public.nfe_notes,
  public.nfe_download_runs, public.nfe_sync_state to service_role;
