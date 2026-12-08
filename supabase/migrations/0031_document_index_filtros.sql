-- 0031_document_index_filtros.sql
-- Filtros avançados por tipo de documento (NFC-e / NF-e / NFS-e).
-- Aditiva e reversível (ver supabase/rollbacks/0031_document_index_filtros_down.sql).
begin;

-- ---------------------------------------------------------------------------
-- Colunas derivadas (preenchidas de forma tolerante a partir do XML)
-- ---------------------------------------------------------------------------
alter table public.document_index
  -- Período: data de autorização/protocolo (alternativa à emissão).
  add column if not exists autorizada_em timestamptz,
  -- NFC-e: forma(s) de pagamento normalizadas e documento do consumidor.
  add column if not exists formas_pagamento text[] not null default '{}'::text[],
  add column if not exists consumidor_documento text,
  -- NF-e: operação, natureza, frete, transportador e papéis de citação.
  add column if not exists tipo_operacao text,
  add column if not exists natureza_operacao text,
  add column if not exists modalidade_frete text,
  add column if not exists transportador_cnpj text,
  add column if not exists transportador_nome text,
  add column if not exists citada_como text[] not null default '{}'::text[],
  -- NFS-e: competência, município, serviço, ISS e alíquota.
  add column if not exists competencia date,
  add column if not exists municipio_incidencia text,
  add column if not exists codigo_servico text,
  add column if not exists iss_retido boolean,
  add column if not exists aliquota numeric(6,2),
  add column if not exists prestador_nome text,
  add column if not exists tomador_nome text,
  add column if not exists intermediario_cnpj text,
  add column if not exists intermediario_nome text;

-- Índices de filtro (company_id primeiro; consultas sempre isoladas por empresa).
create index if not exists idx_doc_idx_company_autorizada
  on public.document_index (company_id, autorizada_em desc, id desc);
create index if not exists idx_doc_idx_company_formas_pagamento
  on public.document_index using gin (formas_pagamento);
create index if not exists idx_doc_idx_company_consumidor
  on public.document_index (company_id, consumidor_documento);
create index if not exists idx_doc_idx_company_tipo_operacao
  on public.document_index (company_id, tipo_operacao);
create index if not exists idx_doc_idx_company_natureza
  on public.document_index (company_id, natureza_operacao);
create index if not exists idx_doc_idx_company_modalidade_frete
  on public.document_index (company_id, modalidade_frete);
create index if not exists idx_doc_idx_company_transportador
  on public.document_index (company_id, transportador_cnpj);
create index if not exists idx_doc_idx_citada_como_gin
  on public.document_index using gin (citada_como);
create index if not exists idx_doc_idx_company_competencia
  on public.document_index (company_id, competencia desc, id desc);
create index if not exists idx_doc_idx_company_municipio
  on public.document_index (company_id, municipio_incidencia);
create index if not exists idx_doc_idx_company_codigo_servico
  on public.document_index (company_id, codigo_servico);
create index if not exists idx_doc_idx_company_iss_retido
  on public.document_index (company_id, iss_retido);
create index if not exists idx_doc_idx_company_aliquota
  on public.document_index (company_id, aliquota);
create index if not exists idx_doc_idx_company_emitente_cnpj
  on public.document_index (company_id, emitente_cnpj);
create index if not exists idx_doc_idx_company_destinatario_cnpj
  on public.document_index (company_id, destinatario_cnpj);

-- ---------------------------------------------------------------------------
-- Situações permitidas nas tabelas de origem (Denegada/Substituída são
-- situações finais da SEFAZ/ADN, não rejeições de transmissão).
-- ---------------------------------------------------------------------------
do $$
begin
  execute 'alter table public.notes drop constraint if exists notes_situacao_check';
  execute $constraint$
    alter table public.notes
      add constraint notes_situacao_check
      check (situacao in (
        'rascunho', 'enviada', 'autorizada', 'rejeitada', 'cancelada', 'denegada'
      ))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfe_notes drop constraint if exists nfe_notes_situacao_check';
  execute $constraint$
    alter table public.nfe_notes
      add constraint nfe_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada', 'denegada'))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfe_emitidas_notes drop constraint if exists nfe_emitidas_notes_situacao_check';
  execute $constraint$
    alter table public.nfe_emitidas_notes
      add constraint nfe_emitidas_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada', 'denegada'))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfse_notes drop constraint if exists nfse_notes_situacao_check';
  execute $constraint$
    alter table public.nfse_notes
      add constraint nfse_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada', 'substituida'))
  $constraint$;
exception when undefined_table then null;
end $$;

-- ---------------------------------------------------------------------------
-- Mutação atômica por etiqueta com refs exatas (diff calculado no servidor).
-- Usada pelo fluxo tri-state do Gmail e pelo Desfazer (sem duplicar vínculos).
-- ---------------------------------------------------------------------------
create or replace function public.apply_document_tag_changes(
  p_company_id uuid,
  p_changes jsonb,
  p_actor uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_change jsonb;
  v_item jsonb;
  v_tag_id text;
  v_action text;
  v_added integer := 0;
  v_removed integer := 0;
  v_rows integer;
begin
  for v_change in select * from jsonb_array_elements(coalesce(p_changes, '[]'::jsonb))
  loop
    v_tag_id := coalesce(v_change->>'tag_id', v_change->>'tagId');
    v_action := lower(coalesce(v_change->>'action', ''));
    if v_tag_id is null or v_action not in ('add', 'remove') then
      raise exception 'Alteração de etiqueta inválida';
    end if;
    if not exists (
      select 1 from public.tags g
       where g.id = v_tag_id::uuid
         and g.company_id = p_company_id
         and (v_action <> 'add' or g.status = 'ativa')
    ) then
      raise exception 'Etiqueta inexistente, inativa ou de outra empresa';
    end if;

    for v_item in select * from jsonb_array_elements(coalesce(v_change->'items', '[]'::jsonb))
    loop
      if v_action = 'add' then
        insert into public.document_tags (company_id, document_type, document_key, tag_id, applied_by, applied_at)
        values (
          p_company_id,
          v_item->>'document_type',
          v_item->>'document_key',
          v_tag_id::uuid,
          p_actor,
          now()
        )
        on conflict (company_id, document_type, document_key, tag_id) do nothing;
        get diagnostics v_rows = row_count;
        if v_rows > 0 then
          v_added := v_added + 1;
          insert into public.document_tag_events
            (company_id, document_type, document_key, tag_id, tag_name, action, actor_user_id)
          select p_company_id, v_item->>'document_type', v_item->>'document_key', g.id, g.name, 'aplicada', p_actor
            from public.tags g where g.id = v_tag_id::uuid;
        end if;
      else
        delete from public.document_tags
         where company_id = p_company_id
           and document_type = v_item->>'document_type'
           and document_key = v_item->>'document_key'
           and tag_id = v_tag_id::uuid;
        get diagnostics v_rows = row_count;
        if v_rows > 0 then
          v_removed := v_removed + 1;
          insert into public.document_tag_events
            (company_id, document_type, document_key, tag_id, tag_name, action, actor_user_id)
          select p_company_id, v_item->>'document_type', v_item->>'document_key', g.id, g.name, 'removida', p_actor
            from public.tags g where g.id = v_tag_id::uuid;
        end if;
      end if;
    end loop;
  end loop;

  return jsonb_build_object('added', v_added, 'removed', v_removed, 'affected', v_added + v_removed);
end;
$$;

revoke all on function public.apply_document_tag_changes(uuid, jsonb, uuid) from anon, authenticated;
grant execute on function public.apply_document_tag_changes(uuid, jsonb, uuid) to service_role;

commit;
