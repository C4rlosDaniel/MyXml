-- scripts/test_document_index_triggers_rollback.sql
-- TESTE SEGURO: roda em transação e termina com ROLLBACK (nenhuma mudança permanente).
-- Prova: INSERT, UPDATE (inclui mudança de chave e preservação), DELETE refletidos no índice.

begin;

do $$
declare
  v_company_id uuid;
  v_note_id uuid := gen_random_uuid();
  v_key1 text := 'TESTE_TRIGGER_000000000000000000000000000001';
  v_key2 text := 'TESTE_TRIGGER_000000000000000000000000000002';
  v_row record;
begin
  select id into v_company_id from public.companies limit 1;
  if v_company_id is null then
    raise exception 'Sem company para teste';
  end if;

  -- INSERT
  insert into public.notes (id, company_id, chave, numero, serie, modelo, emitida_em, valor, situacao, storage_path, created_at, client_name)
  values (v_note_id, v_company_id, v_key1, '999', '1', '65', now(), 123.45, 'autorizada', 'test/path.xml', now(), 'CLIENTE TESTE');

  select * into v_row from public.document_index where company_id = v_company_id and document_type='nfce' and document_key=v_key1;
  if v_row.id is null then raise exception 'FALHA: INSERT não refletiu no índice'; end if;
  if v_row.valor <> 123.45 then raise exception 'FALHA: valor incorreto no índice'; end if;
  if v_row.imported_at is distinct from (select created_at from public.notes where id=v_note_id) then raise exception 'FALHA: imported_at deveria ser created_at da fonte'; end if;
  raise notice 'OK INSERT: id=% valor=% imported_at=%', v_row.id, v_row.valor, v_row.imported_at;

  -- Simula enriquecimento prévio (como Fase 1.4 fará) e depois UPDATE simples na fonte
  update public.document_index
     set emitente_nome = 'EMITENTE ENRIQUECIDO',
         cfops = array['5102'],
         eventos_tipos = array['cancelamento'],
         finalidade = 'nfe_normal',
         origem = 'sefaz_nfce',
         documento_nivel = 'completo'
   where company_id = v_company_id and document_type='nfce' and document_key=v_key1;

  -- UPDATE simples na fonte (não deve apagar enriquecimento)
  update public.notes set valor = 200.00, situacao = 'cancelada' where id = v_note_id;

  select * into v_row from public.document_index where company_id = v_company_id and document_type='nfce' and document_key=v_key1;
  if v_row.valor <> 200.00 then raise exception 'FALHA: UPDATE valor não refletiu'; end if;
  if v_row.situacao <> 'cancelada' then raise exception 'FALHA: UPDATE situacao não refletiu'; end if;
  if v_row.emitente_nome <> 'EMITENTE ENRIQUECIDO' then raise exception 'FALHA: enriquecimento emitente_nome foi apagado'; end if;
  if v_row.cfops <> array['5102'] then raise exception 'FALHA: cfops enriquecido foi apagado'; end if;
  if v_row.eventos_tipos <> array['cancelamento'] then raise exception 'FALHA: eventos_tipos enriquecido foi apagado'; end if;
  if v_row.finalidade <> 'nfe_normal' then raise exception 'FALHA: finalidade enriquecida foi apagada'; end if;
  if v_row.documento_nivel <> 'completo' then raise exception 'FALHA: documento_nivel rebaixou'; end if;
  raise notice 'OK UPDATE preservação: valor=% situacao=% emitente_nome=% cfops=% eventos=% finalidade=% nivel=%', v_row.valor, v_row.situacao, v_row.emitente_nome, v_row.cfops, v_row.eventos_tipos, v_row.finalidade, v_row.documento_nivel;

  -- UPDATE com mudança de chave (deve remover antiga e criar nova)
  update public.notes set chave = v_key2 where id = v_note_id;

  if exists (select 1 from public.document_index where company_id=v_company_id and document_type='nfce' and document_key=v_key1) then
    raise exception 'FALHA: chave antiga não foi removida do índice';
  end if;
  select * into v_row from public.document_index where company_id = v_company_id and document_type='nfce' and document_key=v_key2;
  if v_row.id is null then raise exception 'FALHA: nova chave não foi inserida no índice'; end if;
  if v_row.emitente_nome <> 'EMITENTE ENRIQUECIDO' then raise exception 'FALHA: enriquecimento perdido na mudança de chave'; end if;
  raise notice 'OK UPDATE mudança de chave: old=% removida, new=% presente', v_key1, v_key2;

  -- DELETE
  delete from public.notes where id = v_note_id;
  if exists (select 1 from public.document_index where company_id=v_company_id and document_type='nfce' and document_key=v_key2) then
    raise exception 'FALHA: DELETE não removeu do índice';
  end if;
  raise notice 'OK DELETE: chave % removida do índice', v_key2;
end $$;

-- Mostra que não ficou lixo do teste (dentro da transação ainda existe contexto, mas nada permanente)
select count(*) as linhas_teste_restantes
from public.document_index
where document_key like 'TESTE_TRIGGER_%';

rollback;
