-- 0040_nfe_capture_structure.sql
-- Etapa 2: estrutura base para captura NF-e (NSU por ambiente, pendências, eventos, hash).
begin;

-- Controle de NSU por CNPJ + ambiente (mantém compatibilidade com company_id PK).
alter table public.nfe_sync_state
  add column if not exists ambiente text not null default 'producao',
  add column if not exists max_nsu bigint not null default 0,
  add column if not exists ultima_execucao_at timestamptz null,
  add column if not exists proximo_horario_permitido_at timestamptz null,
  add column if not exists ultimo_cstat text null,
  add column if not exists ultimo_erro text null;

-- Garante unicidade por company+ambiente para evolução futura.
create unique index if not exists uq_nfe_sync_state_company_ambiente
  on public.nfe_sync_state (company_id, ambiente);

-- Metadados de documento (hash/integridade/origem).
alter table public.nfe_notes
  add column if not exists xml_hash text null,
  add column if not exists origem text null,
  add column if not exists documento_nivel text null;

alter table public.nfe_emitidas_notes
  add column if not exists xml_hash text null,
  add column if not exists origem text null,
  add column if not exists documento_nivel text null;

create index if not exists idx_nfe_notes_xml_hash on public.nfe_notes (company_id, xml_hash);
create index if not exists idx_nfe_emitidas_notes_xml_hash on public.nfe_emitidas_notes (company_id, xml_hash);

-- Pendências: chave conhecida sem XML completo / retentativa.
create table if not exists public.nfe_pendencias (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null check (document_type in ('nfe_recebida','nfe_emitida','nfe_citada')),
  chave text not null,
  origem text null,
  motivo text null,
  tentativas int not null default 0,
  next_retry_at timestamptz null,
  resolvido_at timestamptz null,
  ultimo_erro text null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (company_id, document_type, chave)
);

create index if not exists idx_nfe_pendencias_pendentes
  on public.nfe_pendencias (company_id, resolvido_at, next_retry_at);

alter table public.nfe_pendencias enable row level security;

drop policy if exists nfe_pendencias_select on public.nfe_pendencias;
create policy nfe_pendencias_select on public.nfe_pendencias
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_pendencias.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.nfe_pendencias to authenticated;
grant select, insert, update, delete on public.nfe_pendencias to service_role;

-- Eventos de NF-e (cancelamento/CCe/manifestação etc.) por chave.
create table if not exists public.nfe_eventos (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  chave text not null,
  tp_evento text not null,
  n_seq_evento int null,
  dh_evento timestamptz null,
  protocolo text null,
  cstat text null,
  xmotivo text null,
  origem text null,
  xml_storage_path text null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (company_id, chave, tp_evento, n_seq_evento)
);

create index if not exists idx_nfe_eventos_chave on public.nfe_eventos (company_id, chave, dh_evento desc);

alter table public.nfe_eventos enable row level security;

drop policy if exists nfe_eventos_select on public.nfe_eventos;
create policy nfe_eventos_select on public.nfe_eventos
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_eventos.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.nfe_eventos to authenticated;
grant select, insert, update, delete on public.nfe_eventos to service_role;

commit;
