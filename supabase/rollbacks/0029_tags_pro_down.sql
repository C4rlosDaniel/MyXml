-- Desfaz 0029_tags_pro.sql (sem apagar vínculos criados pela funcionalidade).
begin;

drop trigger if exists trg_tags_touch_updated_at on public.tags;
drop function if exists public.tags_touch_updated_at();
drop trigger if exists trg_document_tags_usage on public.document_tags;
drop function if exists public.tags_refresh_usage_count();
drop function if exists public.apply_document_tags(uuid, jsonb, jsonb, jsonb, uuid);
drop table if exists public.tag_jobs;

alter table public.document_tags drop column if exists applied_at;
alter table public.document_tags drop column if exists applied_by;
alter table public.tags drop column if exists usage_count;
alter table public.tags drop column if exists updated_at;
alter table public.tags drop column if exists status;

commit;
