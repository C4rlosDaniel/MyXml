-- 0025_sefaz_throttle.sql
-- Throttle único de SEFAZ por CNPJ da empresa consultada (company_id + tipo).
-- Preparado para homologação: NENHUMA flag é ligada por esta migration.
-- Não transmite eventos e não altera rotas legadas.

begin;

create table if not exists public.sefaz_throttle_state (
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null
    check (document_type in ('nfce', 'nfe_recebida', 'nfe_emitida', 'nfse')),
  next_allowed_at timestamptz,
  last_cstat text,
  consecutive_656 integer not null default 0,
  last_attempt_at timestamptz,
  paused boolean not null default false,
  pause_reason text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (company_id, document_type)
);

create index if not exists idx_sefaz_throttle_liberacao
  on public.sefaz_throttle_state (company_id, document_type, next_allowed_at);

alter table public.sefaz_throttle_state enable row level security;

drop policy if exists sefaz_throttle_state_select on public.sefaz_throttle_state;
create policy sefaz_throttle_state_select on public.sefaz_throttle_state
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = sefaz_throttle_state.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.sefaz_throttle_state to authenticated;
grant select, insert, update, delete on public.sefaz_throttle_state to service_role;

-- Fingerprint do certificado A1 calculado no upload (SHA-256 do PFX).
-- Sem expor o arquivo nem a senha; backfill feito por script fora da migration.
alter table public.company_certificates
  add column if not exists fingerprint_sha256 text;

create unique index if not exists uq_company_certificates_fingerprint
  on public.company_certificates (fingerprint_sha256)
  where fingerprint_sha256 is not null;

-- Motivo da pausa do agendamento (656 repetido), visível em Configurações.
alter table public.document_sync_schedules
  add column if not exists pause_reason text;

commit;
