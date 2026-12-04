-- ============================================================
-- SPED Fiscal (EFD ICMS/IPI)
-- Estrutura isolada: perfis, períodos, documentos normalizados,
-- auditoria, versões geradas e transmissão manual.
-- Nenhum XML original é alterado; o arquivo gerado é versionado.
-- ============================================================

create table if not exists public.sped_profiles (
  id                   uuid primary key default gen_random_uuid(),
  company_id           uuid not null unique references public.companies(id) on delete cascade,
  uf                   text not null default '',
  ie                   text not null default '',
  im                   text,
  cod_mun              text not null default '',
  perfil               text not null default 'C' check (perfil in ('A', 'B', 'C')),
  ind_ativ             text not null default '1' check (ind_ativ in ('0', '1')),
  cod_fin              text not null default '0' check (cod_fin in ('0', '1')),
  layout_versao        text not null default '020',
  regime               text not null default 'simples' check (regime in ('simples', 'normal')),
  fantasia             text,
  cep                  text,
  endereco             text,
  numero               text,
  complemento          text,
  bairro               text,
  telefone             text,
  email                text,
  responsavel_nome     text,
  responsavel_cpf      text,
  responsavel_crc      text,
  captura_automatica   boolean not null default false,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now(),
  updated_by           uuid references public.profiles(id) on delete set null
);

create table if not exists public.sped_periods (
  id             uuid primary key default gen_random_uuid(),
  company_id     uuid not null references public.companies(id) on delete cascade,
  ano            integer not null check (ano between 2000 and 2100),
  mes            integer not null check (mes between 1 and 12),
  dt_ini         date not null,
  dt_fin         date not null,
  status         text not null default 'aberto'
                   check (status in ('aberto', 'normalizado', 'auditado', 'gerado', 'validado', 'transmitido')),
  layout_versao  text not null default '020',
  cod_fin        text not null default '0' check (cod_fin in ('0', '1')),
  created_by     uuid references public.profiles(id) on delete set null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (company_id, ano, mes)
);

create table if not exists public.sped_documents (
  id                uuid primary key default gen_random_uuid(),
  company_id        uuid not null references public.companies(id) on delete cascade,
  period_id         uuid not null references public.sped_periods(id) on delete cascade,
  source            text not null
                      check (source in ('nfce', 'nfe_recebida', 'nfe_emitida', 'cte')),
  source_id         text,
  chave             text not null,
  modelo            text,
  serie             text,
  numero            text,
  dh_emi            timestamptz,
  situacao          text not null default 'desconhecida'
                      check (situacao in ('autorizada', 'cancelada', 'denegada', 'desconhecida')),
  source_situacao   text,
  valor             numeric(14, 2) not null default 0,
  emitente_cnpj     text,
  emitente_nome     text,
  destinatario_cnpj text,
  destinatario_nome text,
  storage_path      text,
  xml_hash          text,
  parse_error       text,
  payload           jsonb not null default '{}'::jsonb,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  unique (company_id, chave)
);

create table if not exists public.sped_document_items (
  id              uuid primary key default gen_random_uuid(),
  document_id     uuid not null references public.sped_documents(id) on delete cascade,
  n_item          integer not null,
  c_prod          text,
  x_prod          text,
  ncm             text,
  cfop            text,
  u_com           text,
  q_com           numeric(18, 5),
  v_un_com        numeric(18, 5),
  v_prod          numeric(14, 2),
  v_desc          numeric(14, 2),
  cst             text,
  csosn           text,
  v_bc_icms       numeric(14, 2),
  p_icms          numeric(8, 4),
  v_icms          numeric(14, 2),
  v_bc_st         numeric(14, 2),
  p_icms_st       numeric(8, 4),
  v_icms_st       numeric(14, 2),
  v_ipi           numeric(14, 2),
  v_pis           numeric(14, 2),
  v_cofins        numeric(14, 2),
  u_trib          text,
  q_trib          numeric(18, 5),
  ean             text,
  raw             jsonb not null default '{}'::jsonb,
  created_at      timestamptz not null default now(),
  unique (document_id, n_item)
);

create table if not exists public.sped_events (
  id             uuid primary key default gen_random_uuid(),
  document_id    uuid not null references public.sped_documents(id) on delete cascade,
  chave          text not null,
  tp_evento      text not null,
  n_seq          integer not null default 1,
  dh_evento      timestamptz,
  c_stat         text,
  x_motivo       text,
  justificativa  text,
  n_prot         text,
  storage_path   text,
  raw            jsonb not null default '{}'::jsonb,
  created_at     timestamptz not null default now(),
  unique (document_id, tp_evento, n_seq)
);

create table if not exists public.sped_normalization_runs (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references public.companies(id) on delete cascade,
  period_id     uuid not null references public.sped_periods(id) on delete cascade,
  status        text not null default 'executando'
                  check (status in ('executando', 'concluido', 'com_erros', 'falhou')),
  total         integer not null default 0,
  normalized    integer not null default 0,
  ignored       integer not null default 0,
  errors        integer not null default 0,
  log           text,
  started_at    timestamptz not null default now(),
  finished_at   timestamptz,
  created_by    uuid references public.profiles(id) on delete set null
);

create table if not exists public.sped_audit_runs (
  id             uuid primary key default gen_random_uuid(),
  company_id     uuid not null references public.companies(id) on delete cascade,
  period_id      uuid not null references public.sped_periods(id) on delete cascade,
  status         text not null default 'executando'
                   check (status in ('executando', 'concluido', 'com_bloqueios', 'falhou')),
  blocking       integer not null default 0,
  warnings       integer not null default 0,
  informational  integer not null default 0,
  total          integer not null default 0,
  log            text,
  started_at     timestamptz not null default now(),
  finished_at    timestamptz,
  created_by     uuid references public.profiles(id) on delete set null
);

create table if not exists public.sped_findings (
  id             uuid primary key default gen_random_uuid(),
  run_id         uuid not null references public.sped_audit_runs(id) on delete cascade,
  company_id     uuid not null references public.companies(id) on delete cascade,
  period_id      uuid not null references public.sped_periods(id) on delete cascade,
  document_id    uuid references public.sped_documents(id) on delete cascade,
  item_id        uuid references public.sped_document_items(id) on delete cascade,
  code           text not null,
  severity       text not null check (severity in ('bloqueante', 'alerta', 'informativo')),
  title          text not null,
  description    text not null,
  field          text,
  suggestion     text,
  status         text not null default 'aberto'
                   check (status in ('aberto', 'confirmado', 'ignorado')),
  resolved_by    uuid references public.profiles(id) on delete set null,
  resolved_at    timestamptz,
  created_at     timestamptz not null default now()
);

create table if not exists public.sped_generation_runs (
  id             uuid primary key default gen_random_uuid(),
  company_id     uuid not null references public.companies(id) on delete cascade,
  period_id      uuid not null references public.sped_periods(id) on delete cascade,
  status         text not null default 'executando'
                   check (status in ('executando', 'concluido', 'falhou')),
  layout_versao  text,
  perfil         text,
  file_id        uuid,
  total_linhas   integer not null default 0,
  totals         jsonb not null default '{}'::jsonb,
  warnings       jsonb not null default '[]'::jsonb,
  log            text,
  started_at     timestamptz not null default now(),
  finished_at    timestamptz,
  created_by     uuid references public.profiles(id) on delete set null
);

create table if not exists public.sped_files (
  id                 uuid primary key default gen_random_uuid(),
  company_id         uuid not null references public.companies(id) on delete cascade,
  period_id          uuid not null references public.sped_periods(id) on delete cascade,
  generation_run_id  uuid references public.sped_generation_runs(id) on delete set null,
  version            integer not null default 1,
  filename           text not null,
  conteudo           text not null,
  hash               text not null,
  storage_path       text,
  status             text not null default 'gerado'
                       check (status in ('gerado', 'validado', 'transmitido', 'rejeitado')),
  recibo             text,
  mensagem           text,
  transmitted_at     timestamptz,
  created_by         uuid references public.profiles(id) on delete set null,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (period_id, version)
);

create table if not exists public.sped_transmissions (
  id          uuid primary key default gen_random_uuid(),
  file_id     uuid not null references public.sped_files(id) on delete cascade,
  company_id  uuid not null references public.companies(id) on delete cascade,
  status      text not null check (status in ('validado', 'transmitido', 'rejeitado')),
  recibo      text,
  mensagem    text,
  user_id     uuid references public.profiles(id) on delete set null,
  created_at  timestamptz not null default now()
);

create index if not exists idx_sped_periods_company on public.sped_periods (company_id, ano, mes);
create index if not exists idx_sped_documents_company_period on public.sped_documents (company_id, period_id);
create index if not exists idx_sped_documents_chave on public.sped_documents (company_id, chave);
create index if not exists idx_sped_items_document on public.sped_document_items (document_id);
create index if not exists idx_sped_events_document on public.sped_events (document_id);
create index if not exists idx_sped_runs_company on public.sped_normalization_runs (company_id, period_id, started_at desc);
create index if not exists idx_sped_audit_company on public.sped_audit_runs (company_id, period_id, started_at desc);
create index if not exists idx_sped_findings_run on public.sped_findings (run_id, severity);
create index if not exists idx_sped_generation_company on public.sped_generation_runs (company_id, period_id, started_at desc);
create index if not exists idx_sped_files_period on public.sped_files (period_id, version desc);
create index if not exists idx_sped_transmissions_file on public.sped_transmissions (file_id, created_at desc);

alter table public.sped_profiles             enable row level security;
alter table public.sped_periods              enable row level security;
alter table public.sped_documents            enable row level security;
alter table public.sped_document_items       enable row level security;
alter table public.sped_events               enable row level security;
alter table public.sped_normalization_runs   enable row level security;
alter table public.sped_audit_runs           enable row level security;
alter table public.sped_findings             enable row level security;
alter table public.sped_generation_runs      enable row level security;
alter table public.sped_files                enable row level security;
alter table public.sped_transmissions        enable row level security;

-- Leitura para admin ou membros da empresa. Escrita apenas pela API (service role).
drop policy if exists sped_profiles_select on public.sped_profiles;
create policy sped_profiles_select on public.sped_profiles
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_profiles.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_periods_select on public.sped_periods;
create policy sped_periods_select on public.sped_periods
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_periods.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_documents_select on public.sped_documents;
create policy sped_documents_select on public.sped_documents
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_documents.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_items_select on public.sped_document_items;
create policy sped_items_select on public.sped_document_items
  for select to authenticated
  using (
    exists (
      select 1 from public.sped_documents d
      where d.id = sped_document_items.document_id
        and (
          public.current_role() = 'admin'
          or exists (
            select 1 from public.company_members cm
            where cm.company_id = d.company_id and cm.user_id = auth.uid()
          )
        )
    )
  );

drop policy if exists sped_events_select on public.sped_events;
create policy sped_events_select on public.sped_events
  for select to authenticated
  using (
    exists (
      select 1 from public.sped_documents d
      where d.id = sped_events.document_id
        and (
          public.current_role() = 'admin'
          or exists (
            select 1 from public.company_members cm
            where cm.company_id = d.company_id and cm.user_id = auth.uid()
          )
        )
    )
  );

drop policy if exists sped_normalization_select on public.sped_normalization_runs;
create policy sped_normalization_select on public.sped_normalization_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_normalization_runs.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_audit_select on public.sped_audit_runs;
create policy sped_audit_select on public.sped_audit_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_audit_runs.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_findings_select on public.sped_findings;
create policy sped_findings_select on public.sped_findings
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_findings.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_generation_select on public.sped_generation_runs;
create policy sped_generation_select on public.sped_generation_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_generation_runs.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_files_select on public.sped_files;
create policy sped_files_select on public.sped_files
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_files.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists sped_transmissions_select on public.sped_transmissions;
create policy sped_transmissions_select on public.sped_transmissions
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sped_transmissions.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.sped_profiles, public.sped_periods, public.sped_documents,
  public.sped_document_items, public.sped_events, public.sped_normalization_runs,
  public.sped_audit_runs, public.sped_findings, public.sped_generation_runs,
  public.sped_files, public.sped_transmissions
  to authenticated;

grant select, insert, update, delete on public.sped_profiles,
  public.sped_periods, public.sped_documents, public.sped_document_items,
  public.sped_events, public.sped_normalization_runs, public.sped_audit_runs,
  public.sped_findings, public.sped_generation_runs, public.sped_files,
  public.sped_transmissions
  to service_role;
