-- Backfill de nomes da NFS-e no índice (prestador/tomador -> emitente/destinatário).
update public.document_index
set
  emitente_nome = coalesce(nullif(emitente_nome, ''), prestador_nome),
  destinatario_nome = coalesce(nullif(destinatario_nome, ''), tomador_nome),
  updated_at = now()
where document_type = 'nfse'
  and (
    coalesce(nullif(emitente_nome, ''), '') = ''
    or coalesce(nullif(destinatario_nome, ''), '') = ''
  )
  and (
    coalesce(nullif(prestador_nome, ''), '') <> ''
    or coalesce(nullif(tomador_nome, ''), '') <> ''
  );
