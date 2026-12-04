-- Rollback de 0017_sped_fiscal.sql
-- Execute apenas em ambiente controlado e após exportar os arquivos SPED gerados.

drop table if exists public.sped_transmissions;
drop table if exists public.sped_files;
drop table if exists public.sped_generation_runs;
drop table if exists public.sped_findings;
drop table if exists public.sped_audit_runs;
drop table if exists public.sped_normalization_runs;
drop table if exists public.sped_events;
drop table if exists public.sped_document_items;
drop table if exists public.sped_documents;
drop table if exists public.sped_periods;
drop table if exists public.sped_profiles;
