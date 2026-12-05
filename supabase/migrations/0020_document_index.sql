-- 0020_document_index.sql
-- Índice físico normalizado para listagem/filtros/totais de documentos fiscais.
-- Fonte de verdade: tabelas notes/nfe_notes/nfe_emitidas_notes/nfse_notes.
-- Regras: identidade (company_id, document_type, document_key); não rebaixar documento_nivel;
-- preservar enriquecimento; imported_at = created_at da fonte no backfill.

begin;

create extension if not exists pg_trgm with schema extensions;

-- ---------------------------------------------------------------------------
-- Tabela
-- ---------------------------------------------------------------------------
create table if not exists public.document_index (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  document_type text not null
    check (document_type in ('nfce', 'nfe_recebida', 'nfe_emitida', 'nfse')),
  source_table text not null
    check (source_table in ('notes', 'nfe_notes', 'nfe_emitidas_notes', 'nfse_notes')),
  source_id uuid not null,
  document_key text not null,
  numero text,
  serie text,
  emitida_em timestamptz,
  imported_at timestamptz not null,
  valor numeric(14,2) not null default 0,
  situacao text null,
  emitente_cnpj text,
  emitente_nome text,
  destinatario_cnpj text,
  destinatario_nome text,
  cfops text[] not null default '{}'::text[],
  eventos_tipos text[] not null default '{}'::text[],
  finalidade text,
  origem text,
  documento_nivel text not null default 'completo'
    check (documento_nivel in ('resumo', 'completo')),
  storage_path text,
  xml_disponivel boolean generated always as (storage_path is not null) stored,

  -- Reserva para fase posterior (Manifestação) - NÃO USAR antes da feature flag.
  manifestacao_situacao text null,
  manifestacao_prazo_em timestamptz null,
  manifestacao_atualizada_em timestamptz null,
  manifestacao_origem text null,

  search_text text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),

  constraint document_index_company_type_key_unique unique (company_id, document_type, document_key),
  constraint document_index_document_key_not_blank check (char_length(trim(document_key)) > 0)
);

-- (source_table, source_id) NÃO único por decisão: identidade lógica é company/type/key.
create index if not exists idx_doc_idx_source
  on public.document_index (source_table, source_id);

create index if not exists idx_doc_idx_company_type_issue
  on public.document_index (company_id, document_type, emitida_em desc, id desc);
create index if not exists idx_doc_idx_company_type_imported
  on public.document_index (company_id, document_type, imported_at desc, id desc);
create index if not exists idx_doc_idx_company_key
  on public.document_index (company_id, document_key);
create index if not exists idx_doc_idx_company_situacao
  on public.document_index (company_id, situacao);
create index if not exists idx_doc_idx_company_serie_numero
  on public.document_index (company_id, serie, numero);
create index if not exists idx_doc_idx_company_valor
  on public.document_index (company_id, valor);
create index if not exists idx_doc_idx_manifestacao
  on public.document_index (company_id, manifestacao_situacao);
create index if not exists idx_doc_idx_cfops_gin
  on public.document_index using gin (cfops);
create index if not exists idx_doc_idx_eventos_tipos_gin
  on public.document_index using gin (eventos_tipos);
create index if not exists idx_doc_idx_search_trgm
  on public.document_index using gin (search_text extensions.gin_trgm_ops);

-- ---------------------------------------------------------------------------
-- RLS
-- ---------------------------------------------------------------------------
alter table public.document_index enable row level security;

drop policy if exists document_index_select on public.document_index;
create policy document_index_select on public.document_index
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = document_index.company_id and cm.user_id = auth.uid()
    )
  );

-- Sem policies de insert/update/delete para authenticated/anon: escrita só service_role.
grant select on public.document_index to authenticated;
grant select, insert, update, delete on public.document_index to service_role;

-- ---------------------------------------------------------------------------
-- Normalização / search_text
-- ---------------------------------------------------------------------------
create or replace function public.document_index_digits(p_text text)
returns text
language sql
immutable
parallel safe
set search_path = public
as $$
  select coalesce(regexp_replace(p_text, '\D', '', 'g'), '');
$$;

create or replace function public.document_index_build_search_text(
  p_document_key text,
  p_numero text,
  p_emitente_cnpj text,
  p_emitente_nome text,
  p_destinatario_cnpj text,
  p_destinatario_nome text
)
returns text
language sql
immutable
parallel safe
set search_path = public
as $$
  select lower(trim(concat_ws(' ',
    coalesce(p_document_key, ''),
    coalesce(p_numero, ''),
    coalesce(regexp_replace(p_numero, '^0+', ''), ''),
    public.document_index_digits(p_emitente_cnpj),
    public.document_index_digits(p_destinatario_cnpj),
    public.document_index_digits(p_document_key),
    coalesce(p_emitente_nome, ''),
    coalesce(p_destinatario_nome, '')
  )));
$$;

-- ---------------------------------------------------------------------------
-- Upsert helper (regra de preservação)
-- ---------------------------------------------------------------------------
create or replace function public.document_index_upsert_row(
  p_company_id uuid,
  p_document_type text,
  p_source_table text,
  p_source_id uuid,
  p_document_key text,
  p_numero text,
  p_serie text,
  p_emitida_em timestamptz,
  p_imported_at timestamptz,
  p_valor numeric(14,2),
  p_situacao text,
  p_emitente_cnpj text,
  p_emitente_nome text,
  p_destinatario_cnpj text,
  p_destinatario_nome text,
  p_cfops text[],
  p_eventos_tipos text[],
  p_finalidade text,
  p_origem text,
  p_documento_nivel text,
  p_storage_path text
)
returns void
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  v_key text := nullif(trim(coalesce(p_document_key, '')), '');
  v_search text;
  v_cfops text[] := coalesce(p_cfops, '{}'::text[]);
  v_eventos text[] := coalesce(p_eventos_tipos, '{}'::text[]);
begin
  if p_company_id is null or v_key is null then
    return;
  end if;

  v_search := public.document_index_build_search_text(
    v_key, p_numero, p_emitente_cnpj, p_emitente_nome, p_destinatario_cnpj, p_destinatario_nome
  );

  insert into public.document_index (
    company_id, document_type, source_table, source_id, document_key,
    numero, serie, emitida_em, imported_at, valor, situacao,
    emitente_cnpj, emitente_nome, destinatario_cnpj, destinatario_nome,
    cfops, eventos_tipos, finalidade, origem, documento_nivel, storage_path,
    search_text, updated_at
  ) values (
    p_company_id, p_document_type, p_source_table, p_source_id, v_key,
    p_numero, p_serie, p_emitida_em, coalesce(p_imported_at, now()), coalesce(p_valor, 0), p_situacao,
    p_emitente_cnpj, p_emitente_nome, p_destinatario_cnpj, p_destinatario_nome,
    v_cfops, v_eventos, p_finalidade, p_origem, coalesce(p_documento_nivel, 'completo'), p_storage_path,
    v_search, now()
  )
  on conflict (company_id, document_type, document_key) do update set
    source_table = excluded.source_table,
    source_id = excluded.source_id,
    numero = excluded.numero,
    serie = excluded.serie,
    emitida_em = excluded.emitida_em,
    imported_at = excluded.imported_at,
    valor = excluded.valor,
    situacao = excluded.situacao,
    emitente_cnpj = coalesce(excluded.emitente_cnpj, public.document_index.emitente_cnpj),
    emitente_nome = coalesce(excluded.emitente_nome, public.document_index.emitente_nome),
    destinatario_cnpj = coalesce(excluded.destinatario_cnpj, public.document_index.destinatario_cnpj),
    destinatario_nome = coalesce(excluded.destinatario_nome, public.document_index.destinatario_nome),
    cfops = case
      when coalesce(array_length(excluded.cfops, 1), 0) > 0 then excluded.cfops
      else public.document_index.cfops
    end,
    eventos_tipos = case
      when coalesce(array_length(excluded.eventos_tipos, 1), 0) > 0 then excluded.eventos_tipos
      else public.document_index.eventos_tipos
    end,
    finalidade = coalesce(excluded.finalidade, public.document_index.finalidade),
    origem = coalesce(excluded.origem, public.document_index.origem),
    documento_nivel = case
      when public.document_index.documento_nivel = 'completo' or excluded.documento_nivel = 'completo'
        then 'completo'
      else 'resumo'
    end,
    storage_path = coalesce(excluded.storage_path, public.document_index.storage_path),
    search_text = excluded.search_text,
    updated_at = now();
end;
$$;

create or replace function public.document_index_delete_row(
  p_company_id uuid,
  p_document_type text,
  p_document_key text
)
returns void
language sql
security definer
set search_path = public
as $$
  delete from public.document_index di
   where di.company_id = p_company_id
     and di.document_type = p_document_type
     and di.document_key = nullif(trim(coalesce(p_document_key, '')), '');
$$;

-- ---------------------------------------------------------------------------
-- Triggers: notes (NFC-e)
-- ---------------------------------------------------------------------------
create or replace function public.document_index_sync_notes()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  v_old_key text;
  v_new_key text;
begin
  if tg_op = 'DELETE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null then
      perform public.document_index_delete_row(old.company_id, 'nfce', v_old_key);
    end if;
    return old;
  end if;

  v_new_key := nullif(trim(coalesce(new.chave, '')), '');
  if tg_op = 'UPDATE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null and v_old_key is distinct from v_new_key then
      perform public.document_index_delete_row(old.company_id, 'nfce', v_old_key);
    end if;
  end if;

  if v_new_key is null then
    return new;
  end if;

  perform public.document_index_upsert_row(
    p_company_id => new.company_id,
    p_document_type => 'nfce',
    p_source_table => 'notes',
    p_source_id => new.id,
    p_document_key => v_new_key,
    p_numero => new.numero,
    p_serie => new.serie,
    p_emitida_em => new.emitida_em,
    p_imported_at => new.created_at,
    p_valor => new.valor,
    p_situacao => new.situacao,
    p_emitente_cnpj => null,
    p_emitente_nome => null,
    p_destinatario_cnpj => null,
    p_destinatario_nome => new.client_name,
    p_cfops => '{}'::text[],
    p_eventos_tipos => '{}'::text[],
    p_finalidade => null,
    p_origem => 'sefaz_nfce',
    p_documento_nivel => 'completo',
    p_storage_path => new.storage_path
  );
  return new;
end;
$$;

drop trigger if exists trg_document_index_notes on public.notes;
create trigger trg_document_index_notes
after insert or update or delete on public.notes
for each row execute function public.document_index_sync_notes();

-- ---------------------------------------------------------------------------
-- Triggers: nfe_notes (NF-e recebida)
-- ---------------------------------------------------------------------------
create or replace function public.document_index_sync_nfe_notes()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  v_old_key text;
  v_new_key text;
begin
  if tg_op = 'DELETE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null then
      perform public.document_index_delete_row(old.company_id, 'nfe_recebida', v_old_key);
    end if;
    return old;
  end if;

  v_new_key := nullif(trim(coalesce(new.chave, '')), '');
  if tg_op = 'UPDATE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null and v_old_key is distinct from v_new_key then
      perform public.document_index_delete_row(old.company_id, 'nfe_recebida', v_old_key);
    end if;
  end if;

  if v_new_key is null then
    return new;
  end if;

  perform public.document_index_upsert_row(
    p_company_id => new.company_id,
    p_document_type => 'nfe_recebida',
    p_source_table => 'nfe_notes',
    p_source_id => new.id,
    p_document_key => v_new_key,
    p_numero => new.numero,
    p_serie => new.serie,
    p_emitida_em => new.emitida_em,
    p_imported_at => new.created_at,
    p_valor => new.valor,
    p_situacao => new.situacao,
    p_emitente_cnpj => new.emitente_cnpj,
    p_emitente_nome => null,
    p_destinatario_cnpj => new.destinatario_cnpj,
    p_destinatario_nome => null,
    p_cfops => '{}'::text[],
    p_eventos_tipos => '{}'::text[],
    p_finalidade => null,
    p_origem => 'sefaz_distdfe',
    p_documento_nivel => 'completo',
    p_storage_path => new.storage_path
  );
  return new;
end;
$$;

drop trigger if exists trg_document_index_nfe_notes on public.nfe_notes;
create trigger trg_document_index_nfe_notes
after insert or update or delete on public.nfe_notes
for each row execute function public.document_index_sync_nfe_notes();

-- ---------------------------------------------------------------------------
-- Triggers: nfe_emitidas_notes (NF-e emitida)
-- ---------------------------------------------------------------------------
create or replace function public.document_index_sync_nfe_emitidas()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  v_old_key text;
  v_new_key text;
begin
  if tg_op = 'DELETE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null then
      perform public.document_index_delete_row(old.company_id, 'nfe_emitida', v_old_key);
    end if;
    return old;
  end if;

  v_new_key := nullif(trim(coalesce(new.chave, '')), '');
  if tg_op = 'UPDATE' then
    v_old_key := nullif(trim(coalesce(old.chave, '')), '');
    if v_old_key is not null and v_old_key is distinct from v_new_key then
      perform public.document_index_delete_row(old.company_id, 'nfe_emitida', v_old_key);
    end if;
  end if;

  if v_new_key is null then
    return new;
  end if;

  perform public.document_index_upsert_row(
    p_company_id => new.company_id,
    p_document_type => 'nfe_emitida',
    p_source_table => 'nfe_emitidas_notes',
    p_source_id => new.id,
    p_document_key => v_new_key,
    p_numero => new.numero,
    p_serie => new.serie,
    p_emitida_em => new.emitida_em,
    p_imported_at => new.created_at,
    p_valor => new.valor,
    p_situacao => new.situacao,
    p_emitente_cnpj => new.emitente_cnpj,
    p_emitente_nome => null,
    p_destinatario_cnpj => new.destinatario_cnpj,
    p_destinatario_nome => null,
    p_cfops => '{}'::text[],
    p_eventos_tipos => '{}'::text[],
    p_finalidade => null,
    p_origem => 'sefaz_consulta_chave',
    p_documento_nivel => 'completo',
    p_storage_path => new.storage_path
  );
  return new;
end;
$$;

drop trigger if exists trg_document_index_nfe_emitidas on public.nfe_emitidas_notes;
create trigger trg_document_index_nfe_emitidas
after insert or update or delete on public.nfe_emitidas_notes
for each row execute function public.document_index_sync_nfe_emitidas();

-- ---------------------------------------------------------------------------
-- Triggers: nfse_notes (NFS-e)
-- document_key = coalesce(nullif(chave,''), nsu::text) — mesmo padrão do backend/documents e tags.
-- ---------------------------------------------------------------------------
create or replace function public.document_index_sync_nfse_notes()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  v_old_key text;
  v_new_key text;
begin
  if tg_op = 'DELETE' then
    v_old_key := coalesce(nullif(trim(coalesce(old.chave, '')), ''), old.nsu::text);
    if v_old_key is not null then
      perform public.document_index_delete_row(old.company_id, 'nfse', v_old_key);
    end if;
    return old;
  end if;

  v_new_key := coalesce(nullif(trim(coalesce(new.chave, '')), ''), new.nsu::text);
  if tg_op = 'UPDATE' then
    v_old_key := coalesce(nullif(trim(coalesce(old.chave, '')), ''), old.nsu::text);
    if v_old_key is not null and v_old_key is distinct from v_new_key then
      perform public.document_index_delete_row(old.company_id, 'nfse', v_old_key);
    end if;
  end if;

  if v_new_key is null then
    return new;
  end if;

  perform public.document_index_upsert_row(
    p_company_id => new.company_id,
    p_document_type => 'nfse',
    p_source_table => 'nfse_notes',
    p_source_id => new.id,
    p_document_key => v_new_key,
    p_numero => new.numero,
    p_serie => new.serie,
    p_emitida_em => new.emitida_em,
    p_imported_at => new.created_at,
    p_valor => new.valor,
    p_situacao => new.situacao,
    p_emitente_cnpj => new.prestador_cnpj,
    p_emitente_nome => null,
    p_destinatario_cnpj => new.tomador_cnpj,
    p_destinatario_nome => null,
    p_cfops => '{}'::text[],
    p_eventos_tipos => '{}'::text[],
    p_finalidade => null,
    p_origem => 'adn_nfse',
    p_documento_nivel => 'completo',
    p_storage_path => new.storage_path
  );
  return new;
end;
$$;

drop trigger if exists trg_document_index_nfse_notes on public.nfse_notes;
create trigger trg_document_index_nfse_notes
after insert or update or delete on public.nfse_notes
for each row execute function public.document_index_sync_nfse_notes();

-- ---------------------------------------------------------------------------
-- Validação pré-backfill (falha segura)
-- ---------------------------------------------------------------------------
do $$
declare
  v_bad bigint;
begin
  select count(*) into v_bad from public.notes where valor is null or valor < -999999999999.99 or valor > 999999999999.99;
  if v_bad > 0 then raise exception '0020 abortado: notes possui valor inválido (% linhas)', v_bad; end if;

  select count(*) into v_bad from public.nfe_notes where valor is null or valor < -999999999999.99 or valor > 999999999999.99;
  if v_bad > 0 then raise exception '0020 abortado: nfe_notes possui valor inválido (% linhas)', v_bad; end if;

  select count(*) into v_bad from public.nfe_emitidas_notes where valor is null or valor < -999999999999.99 or valor > 999999999999.99;
  if v_bad > 0 then raise exception '0020 abortado: nfe_emitidas_notes possui valor inválido (% linhas)', v_bad; end if;

  select count(*) into v_bad from public.nfse_notes where valor is null or valor < -999999999999.99 or valor > 999999999999.99;
  if v_bad > 0 then raise exception '0020 abortado: nfse_notes possui valor inválido (% linhas)', v_bad; end if;
end $$;

-- ---------------------------------------------------------------------------
-- Backfill idempotente (imported_at = created_at da fonte; origem conservadora)
-- ---------------------------------------------------------------------------

-- notes (NFC-e)
insert into public.document_index (
  company_id, document_type, source_table, source_id, document_key,
  numero, serie, emitida_em, imported_at, valor, situacao,
  emitente_cnpj, emitente_nome, destinatario_cnpj, destinatario_nome,
  cfops, eventos_tipos, finalidade, origem, documento_nivel, storage_path,
  search_text, updated_at
)
select
  n.company_id,
  'nfce',
  'notes',
  n.id,
  nullif(trim(coalesce(n.chave, '')), ''),
  n.numero,
  n.serie,
  n.emitida_em,
  n.created_at,
  coalesce(n.valor, 0),
  n.situacao,
  null,
  null,
  null,
  n.client_name,
  '{}'::text[],
  '{}'::text[],
  null,
  'sefaz_nfce',
  'completo',
  n.storage_path,
  public.document_index_build_search_text(n.chave, n.numero, null, null, null, n.client_name),
  now()
from public.notes n
where nullif(trim(coalesce(n.chave, '')), '') is not null
on conflict (company_id, document_type, document_key) do update set
  source_table = excluded.source_table,
  source_id = excluded.source_id,
  numero = excluded.numero,
  serie = excluded.serie,
  emitida_em = excluded.emitida_em,
  imported_at = excluded.imported_at,
  valor = excluded.valor,
  situacao = excluded.situacao,
  emitente_cnpj = coalesce(excluded.emitente_cnpj, public.document_index.emitente_cnpj),
  emitente_nome = coalesce(excluded.emitente_nome, public.document_index.emitente_nome),
  destinatario_cnpj = coalesce(excluded.destinatario_cnpj, public.document_index.destinatario_cnpj),
  destinatario_nome = coalesce(excluded.destinatario_nome, public.document_index.destinatario_nome),
  cfops = case when coalesce(array_length(excluded.cfops, 1), 0) > 0 then excluded.cfops else public.document_index.cfops end,
  eventos_tipos = case when coalesce(array_length(excluded.eventos_tipos, 1), 0) > 0 then excluded.eventos_tipos else public.document_index.eventos_tipos end,
  finalidade = coalesce(excluded.finalidade, public.document_index.finalidade),
  origem = coalesce(excluded.origem, public.document_index.origem),
  documento_nivel = case when public.document_index.documento_nivel = 'completo' or excluded.documento_nivel = 'completo' then 'completo' else 'resumo' end,
  storage_path = coalesce(excluded.storage_path, public.document_index.storage_path),
  search_text = excluded.search_text,
  updated_at = now();

-- nfe_notes (NF-e recebida) - origem NULL no backfill (não inventar)
insert into public.document_index (
  company_id, document_type, source_table, source_id, document_key,
  numero, serie, emitida_em, imported_at, valor, situacao,
  emitente_cnpj, emitente_nome, destinatario_cnpj, destinatario_nome,
  cfops, eventos_tipos, finalidade, origem, documento_nivel, storage_path,
  search_text, updated_at
)
select
  n.company_id,
  'nfe_recebida',
  'nfe_notes',
  n.id,
  nullif(trim(coalesce(n.chave, '')), ''),
  n.numero,
  n.serie,
  n.emitida_em,
  n.created_at,
  coalesce(n.valor, 0),
  n.situacao,
  n.emitente_cnpj,
  null,
  n.destinatario_cnpj,
  null,
  '{}'::text[],
  '{}'::text[],
  null,
  null,
  'completo',
  n.storage_path,
  public.document_index_build_search_text(n.chave, n.numero, n.emitente_cnpj, null, n.destinatario_cnpj, null),
  now()
from public.nfe_notes n
where nullif(trim(coalesce(n.chave, '')), '') is not null
on conflict (company_id, document_type, document_key) do update set
  source_table = excluded.source_table,
  source_id = excluded.source_id,
  numero = excluded.numero,
  serie = excluded.serie,
  emitida_em = excluded.emitida_em,
  imported_at = excluded.imported_at,
  valor = excluded.valor,
  situacao = excluded.situacao,
  emitente_cnpj = coalesce(excluded.emitente_cnpj, public.document_index.emitente_cnpj),
  emitente_nome = coalesce(excluded.emitente_nome, public.document_index.emitente_nome),
  destinatario_cnpj = coalesce(excluded.destinatario_cnpj, public.document_index.destinatario_cnpj),
  destinatario_nome = coalesce(excluded.destinatario_nome, public.document_index.destinatario_nome),
  cfops = case when coalesce(array_length(excluded.cfops, 1), 0) > 0 then excluded.cfops else public.document_index.cfops end,
  eventos_tipos = case when coalesce(array_length(excluded.eventos_tipos, 1), 0) > 0 then excluded.eventos_tipos else public.document_index.eventos_tipos end,
  finalidade = coalesce(excluded.finalidade, public.document_index.finalidade),
  origem = coalesce(excluded.origem, public.document_index.origem),
  documento_nivel = case when public.document_index.documento_nivel = 'completo' or excluded.documento_nivel = 'completo' then 'completo' else 'resumo' end,
  storage_path = coalesce(excluded.storage_path, public.document_index.storage_path),
  search_text = excluded.search_text,
  updated_at = now();

-- nfe_emitidas_notes (NF-e emitida) - origem NULL no backfill
insert into public.document_index (
  company_id, document_type, source_table, source_id, document_key,
  numero, serie, emitida_em, imported_at, valor, situacao,
  emitente_cnpj, emitente_nome, destinatario_cnpj, destinatario_nome,
  cfops, eventos_tipos, finalidade, origem, documento_nivel, storage_path,
  search_text, updated_at
)
select
  n.company_id,
  'nfe_emitida',
  'nfe_emitidas_notes',
  n.id,
  nullif(trim(coalesce(n.chave, '')), ''),
  n.numero,
  n.serie,
  n.emitida_em,
  n.created_at,
  coalesce(n.valor, 0),
  n.situacao,
  n.emitente_cnpj,
  null,
  n.destinatario_cnpj,
  null,
  '{}'::text[],
  '{}'::text[],
  null,
  null,
  'completo',
  n.storage_path,
  public.document_index_build_search_text(n.chave, n.numero, n.emitente_cnpj, null, n.destinatario_cnpj, null),
  now()
from public.nfe_emitidas_notes n
where nullif(trim(coalesce(n.chave, '')), '') is not null
on conflict (company_id, document_type, document_key) do update set
  source_table = excluded.source_table,
  source_id = excluded.source_id,
  numero = excluded.numero,
  serie = excluded.serie,
  emitida_em = excluded.emitida_em,
  imported_at = excluded.imported_at,
  valor = excluded.valor,
  situacao = excluded.situacao,
  emitente_cnpj = coalesce(excluded.emitente_cnpj, public.document_index.emitente_cnpj),
  emitente_nome = coalesce(excluded.emitente_nome, public.document_index.emitente_nome),
  destinatario_cnpj = coalesce(excluded.destinatario_cnpj, public.document_index.destinatario_cnpj),
  destinatario_nome = coalesce(excluded.destinatario_nome, public.document_index.destinatario_nome),
  cfops = case when coalesce(array_length(excluded.cfops, 1), 0) > 0 then excluded.cfops else public.document_index.cfops end,
  eventos_tipos = case when coalesce(array_length(excluded.eventos_tipos, 1), 0) > 0 then excluded.eventos_tipos else public.document_index.eventos_tipos end,
  finalidade = coalesce(excluded.finalidade, public.document_index.finalidade),
  origem = coalesce(excluded.origem, public.document_index.origem),
  documento_nivel = case when public.document_index.documento_nivel = 'completo' or excluded.documento_nivel = 'completo' then 'completo' else 'resumo' end,
  storage_path = coalesce(excluded.storage_path, public.document_index.storage_path),
  search_text = excluded.search_text,
  updated_at = now();

-- nfse_notes (NFS-e) - origem NULL no backfill
insert into public.document_index (
  company_id, document_type, source_table, source_id, document_key,
  numero, serie, emitida_em, imported_at, valor, situacao,
  emitente_cnpj, emitente_nome, destinatario_cnpj, destinatario_nome,
  cfops, eventos_tipos, finalidade, origem, documento_nivel, storage_path,
  search_text, updated_at
)
select
  n.company_id,
  'nfse',
  'nfse_notes',
  n.id,
  coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text),
  n.numero,
  n.serie,
  n.emitida_em,
  n.created_at,
  coalesce(n.valor, 0),
  n.situacao,
  n.prestador_cnpj,
  null,
  n.tomador_cnpj,
  null,
  '{}'::text[],
  '{}'::text[],
  null,
  null,
  'completo',
  n.storage_path,
  public.document_index_build_search_text(coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text), n.numero, n.prestador_cnpj, null, n.tomador_cnpj, null),
  now()
from public.nfse_notes n
where coalesce(nullif(trim(coalesce(n.chave, '')), ''), n.nsu::text) is not null
on conflict (company_id, document_type, document_key) do update set
  source_table = excluded.source_table,
  source_id = excluded.source_id,
  numero = excluded.numero,
  serie = excluded.serie,
  emitida_em = excluded.emitida_em,
  imported_at = excluded.imported_at,
  valor = excluded.valor,
  situacao = excluded.situacao,
  emitente_cnpj = coalesce(excluded.emitente_cnpj, public.document_index.emitente_cnpj),
  emitente_nome = coalesce(excluded.emitente_nome, public.document_index.emitente_nome),
  destinatario_cnpj = coalesce(excluded.destinatario_cnpj, public.document_index.destinatario_cnpj),
  destinatario_nome = coalesce(excluded.destinatario_nome, public.document_index.destinatario_nome),
  cfops = case when coalesce(array_length(excluded.cfops, 1), 0) > 0 then excluded.cfops else public.document_index.cfops end,
  eventos_tipos = case when coalesce(array_length(excluded.eventos_tipos, 1), 0) > 0 then excluded.eventos_tipos else public.document_index.eventos_tipos end,
  finalidade = coalesce(excluded.finalidade, public.document_index.finalidade),
  origem = coalesce(excluded.origem, public.document_index.origem),
  documento_nivel = case when public.document_index.documento_nivel = 'completo' or excluded.documento_nivel = 'completo' then 'completo' else 'resumo' end,
  storage_path = coalesce(excluded.storage_path, public.document_index.storage_path),
  search_text = excluded.search_text,
  updated_at = now();

commit;
