-- 0047_nfe_emitida_ingest.sql
-- Canal de entrada de chaves de NF-e emitida.
--
-- A SEFAZ nao lista as NF-e emitidas pelo proprio CNPJ (distDFe/cStat 641).
-- Este canal permite que a fonte autoritativa (ERP, exportacao de XML, script
-- ou contador) envie as chaves para o MyXml. Cada chave continua sendo
-- consultada no autorizador da UF; nenhuma nota e emitida ou transmitida.
begin;

create table if not exists public.nfe_emitida_ingest_tokens (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references public.companies(id) on delete cascade,
  created_by    uuid references public.profiles(id) on delete set null,
  label         text,
  token_prefix  text not null,
  token_hash    text not null,
  created_at    timestamptz not null default now(),
  last_used_at  timestamptz,
  revoked_at    timestamptz
);

create unique index if not exists uq_nfe_emitida_ingest_tokens_hash
  on public.nfe_emitida_ingest_tokens (token_hash);

-- Um token ativo por empresa. A rotacao revoga o anterior antes de inserir.
create unique index if not exists uq_nfe_emitida_ingest_tokens_ativa
  on public.nfe_emitida_ingest_tokens (company_id)
  where revoked_at is null;

create table if not exists public.nfe_emitida_ingest_runs (
  id                uuid primary key default gen_random_uuid(),
  company_id        uuid not null references public.companies(id) on delete cascade,
  token_id          uuid references public.nfe_emitida_ingest_tokens(id) on delete set null,
  user_id           uuid references public.profiles(id) on delete set null,
  origem            text not null default 'integracao',
  nome_arquivo      text,
  total_recebidas   integer not null default 0,
  total_validas     integer not null default 0,
  total_novas       integer not null default 0,
  total_duplicadas  integer not null default 0,
  total_rejeitadas  integer not null default 0,
  detalhes          jsonb not null default '[]'::jsonb,
  mensagem          text,
  created_at        timestamptz not null default now()
);

create index if not exists idx_nfe_emitida_ingest_runs_company
  on public.nfe_emitida_ingest_runs (company_id, created_at desc);

alter table public.nfe_emitidas_runs
  add column if not exists origem text not null default 'manual';

alter table public.nfe_emitidas_runs
  add column if not exists token_id uuid
    references public.nfe_emitida_ingest_tokens(id) on delete set null;

alter table public.nfe_emitidas_runs
  drop constraint if exists nfe_emitidas_runs_modo_check;

alter table public.nfe_emitidas_runs
  add constraint nfe_emitidas_runs_modo_check
  check (modo in ('por_chaves', 'por_periodo', 'automatico'));

create index if not exists idx_nfe_emitidas_notes_company_updated
  on public.nfe_emitidas_notes (company_id, updated_at asc);

alter table public.nfe_emitida_ingest_tokens enable row level security;
alter table public.nfe_emitida_ingest_runs enable row level security;

-- O token em si nunca e exposto para o navegador. Somente o backend
-- (service_role) le a tabela de tokens.
drop policy if exists nfe_emitida_ingest_runs_select on public.nfe_emitida_ingest_runs;
create policy nfe_emitida_ingest_runs_select on public.nfe_emitida_ingest_runs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = nfe_emitida_ingest_runs.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.nfe_emitida_ingest_runs to authenticated;
grant select, insert, update, delete on public.nfe_emitida_ingest_tokens,
  public.nfe_emitida_ingest_runs to service_role;

commit;
