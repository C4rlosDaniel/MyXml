-- 0053_enable_manifestacao_global.sql
-- Habilita Ciência da Operação automática para configurações novas e existentes.
begin;

insert into public.system_settings (key, value)
values (
  'automation',
  '{"manifestacao_enabled": true}'::jsonb
)
on conflict (key) do update
set value = public.system_settings.value || '{"manifestacao_enabled": true}'::jsonb,
    updated_at = now();

update public.document_sync_configs
set manifestacao_ciencia_auto = true,
    updated_at = now();

commit;
