-- 0022_nfe_notes_documento_nivel.sql
-- Corrige semântica resumo/completo para NF-e recebida (Fase 1.4).
-- resNFe pode ser salvo como resumo; promoção para completo ocorre quando procNFe/consChNFe chega.
-- Nunca rebaixa: garantido pela função document_index_upsert_row (0020).

begin;

alter table public.nfe_notes
  add column if not exists documento_nivel text not null default 'completo'
    check (documento_nivel in ('resumo', 'completo'));

comment on column public.nfe_notes.documento_nivel is
  'resumo=resNFe sem XML completo; completo=procNFe/consChNFe. Promove, nunca rebaixa.';

-- Atualiza trigger para respeitar NEW.documento_nivel.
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
    p_documento_nivel => coalesce(new.documento_nivel, 'completo'),
    p_storage_path => new.storage_path
  );
  return new;
end;
$$;

commit;
