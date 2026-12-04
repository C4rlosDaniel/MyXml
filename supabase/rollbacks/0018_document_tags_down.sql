-- Rollback de 0018_document_tags.sql

drop table if exists public.document_tag_events;
drop table if exists public.document_tags;
drop table if exists public.tags;
