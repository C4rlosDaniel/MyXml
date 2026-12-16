-- 0052_sync_type_preferences.sql
-- Preferências independentes de tipos na busca automática.
begin;

alter table public.document_sync_configs
  add column if not exists type_preferences jsonb not null
  default '[{"type":"nfe_recebida","enabled":true,"position":0},{"type":"nfce","enabled":true,"position":1},{"type":"nfe_emitida","enabled":true,"position":2},{"type":"nfse","enabled":true,"position":3}]'::jsonb;

update public.document_sync_configs cfg
set type_preferences = (
  select jsonb_agg(
    jsonb_build_object(
      'type', item.value,
      'enabled', true,
      'position', item.ordinality - 1
    )
    order by item.ordinality
  )
  from jsonb_array_elements_text(cfg.priority_order) with ordinality as item(value, ordinality)
  where item.value in ('nfe_recebida', 'nfce', 'nfe_emitida', 'nfse')
)
where cfg.enabled = true
  and jsonb_typeof(cfg.priority_order) = 'array'
  and jsonb_array_length(cfg.priority_order) > 0;

commit;
