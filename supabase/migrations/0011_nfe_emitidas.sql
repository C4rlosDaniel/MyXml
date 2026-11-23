-- NF-e emitida pelo CNPJ (consulta por chave no autorizador da UF).
-- Tabelas separadas das NF-e recebidas: aqui não existe NSU da AN.

create table if not exists public.nfe_emitidas_notes (
  id                uuid primary key default gen_random_uuid(),
  company_id        uuid not null references public.companies(id) on delete cascade,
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
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  unique (company_id, chave)
);

create table if not exists public.nfe_emitidas_runs (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references public.companies(id) on delete cascade,
  user_id       uuid references public.profiles(id) on delete set null,
  status        text not null default 'executando'
                   check (status in ('executando', 'concluido', 'com_erros', 'falhou', 'interrompido')),
  chaves        jsonb not null default '[]'::jsonb,
  indice        integer not null default 0,
  total         integer not null default 0,
  consultadas   integer not null default 0,
  ja_existiam   integer not null default 0,
  erros         integer not null default 0,
  progresso     integer not null default 0,
  mensagem      text,
  log           text,
  started_at    timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  finished_at   timestamptz
);

create index if not exists idx_nfe_emitidas_notes_company
  on public.nfe_emitidas_notes (company_id);
create index if not exists idx_nfe_emitidas_runs_company
  on public.nfe_emitidas_runs (company_id);
create index if not exists idx_nfe_emitidas_runs_retomada
  on public.nfe_emitidas_runs (company_id, status, atualizado_em);

alter table public.nfe_emitidas_notes enable row level security;
alter table public.nfe_emitidas_runs enable row level security;

drop policy if exists nfe_emitidas_notes_select on public.nfe_emitidas_notes;
create policy nfe_emitidas_notes_select on public.nfe_emitidas_notes
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_emitidas_notes.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists nfe_emitidas_runs_select on public.nfe_emitidas_runs;
create policy nfe_emitidas_runs_select on public.nfe_emitidas_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or user_id = auth.uid()
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_emitidas_runs.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.nfe_emitidas_notes, public.nfe_emitidas_runs to authenticated;
grant select, insert, update, delete on public.nfe_emitidas_notes,
  public.nfe_emitidas_runs to service_role;
