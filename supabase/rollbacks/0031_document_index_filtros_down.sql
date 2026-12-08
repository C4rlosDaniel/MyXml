-- Rollback da 0031: remove colunas/índices/função aditivos.
-- Não remove dados existentes de outras colunas.
begin;

-- Restaura as restrições originais. Se já houver situações novas, o rollback
-- falha sem apagar dados; remova/classifique esses registros por processo separado.
do $$
begin
  execute 'alter table public.notes drop constraint if exists notes_situacao_check';
  execute $constraint$
    alter table public.notes
      add constraint notes_situacao_check
      check (situacao in ('rascunho', 'enviada', 'autorizada', 'rejeitada', 'cancelada'))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfe_notes drop constraint if exists nfe_notes_situacao_check';
  execute $constraint$
    alter table public.nfe_notes
      add constraint nfe_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada'))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfe_emitidas_notes drop constraint if exists nfe_emitidas_notes_situacao_check';
  execute $constraint$
    alter table public.nfe_emitidas_notes
      add constraint nfe_emitidas_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada'))
  $constraint$;
exception when undefined_table then null;
end $$;

do $$
begin
  execute 'alter table public.nfse_notes drop constraint if exists nfse_notes_situacao_check';
  execute $constraint$
    alter table public.nfse_notes
      add constraint nfse_notes_situacao_check
      check (situacao in ('autorizada', 'cancelada'))
  $constraint$;
exception when undefined_table then null;
end $$;

drop function if exists public.apply_document_tag_changes(uuid, jsonb, uuid);

drop index if exists public.idx_doc_idx_company_autorizada;
drop index if exists public.idx_doc_idx_company_formas_pagamento;
drop index if exists public.idx_doc_idx_company_consumidor;
drop index if exists public.idx_doc_idx_company_tipo_operacao;
drop index if exists public.idx_doc_idx_company_natureza;
drop index if exists public.idx_doc_idx_company_modalidade_frete;
drop index if exists public.idx_doc_idx_company_transportador;
drop index if exists public.idx_doc_idx_citada_como_gin;
drop index if exists public.idx_doc_idx_company_competencia;
drop index if exists public.idx_doc_idx_company_municipio;
drop index if exists public.idx_doc_idx_company_codigo_servico;
drop index if exists public.idx_doc_idx_company_iss_retido;
drop index if exists public.idx_doc_idx_company_aliquota;
drop index if exists public.idx_doc_idx_company_emitente_cnpj;
drop index if exists public.idx_doc_idx_company_destinatario_cnpj;

alter table public.document_index
  drop column if exists autorizada_em,
  drop column if exists formas_pagamento,
  drop column if exists consumidor_documento,
  drop column if exists tipo_operacao,
  drop column if exists natureza_operacao,
  drop column if exists modalidade_frete,
  drop column if exists transportador_cnpj,
  drop column if exists transportador_nome,
  drop column if exists citada_como,
  drop column if exists competencia,
  drop column if exists municipio_incidencia,
  drop column if exists codigo_servico,
  drop column if exists iss_retido,
  drop column if exists aliquota,
  drop column if exists prestador_nome,
  drop column if exists tomador_nome,
  drop column if exists intermediario_cnpj,
  drop column if exists intermediario_nome;

commit;
