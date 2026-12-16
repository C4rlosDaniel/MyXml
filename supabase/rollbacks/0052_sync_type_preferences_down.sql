begin;

alter table public.document_sync_configs
  drop column if exists type_preferences;

commit;
