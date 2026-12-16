begin;

update public.document_sync_configs
set manifestacao_ciencia_auto = false,
    updated_at = now();

update public.system_settings
set value = value || '{"manifestacao_enabled": false}'::jsonb,
    updated_at = now()
where key = 'automation';

commit;
