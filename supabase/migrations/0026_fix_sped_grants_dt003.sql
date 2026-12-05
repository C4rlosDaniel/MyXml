-- 0026_fix_sped_grants_dt003.sql
-- DT-003: remove grants excessivos nas tabelas sped_*.
-- API usa service_role; clientes usam RLS + SELECT (quando aplicável).
-- Não amplia grants.

begin;

revoke all privileges on table
  public.sped_periods,
  public.sped_files,
  public.sped_documents,
  public.sped_document_items,
  public.sped_events,
  public.sped_audit_runs,
  public.sped_findings,
  public.sped_profiles,
  public.sped_generation_runs,
  public.sped_transmissions,
  public.sped_normalization_runs
from anon, authenticated;

grant select on table
  public.sped_periods,
  public.sped_files,
  public.sped_documents,
  public.sped_document_items,
  public.sped_events,
  public.sped_audit_runs,
  public.sped_findings,
  public.sped_profiles,
  public.sped_generation_runs,
  public.sped_transmissions,
  public.sped_normalization_runs
to authenticated;

grant select, insert, update, delete on table
  public.sped_periods,
  public.sped_files,
  public.sped_documents,
  public.sped_document_items,
  public.sped_events,
  public.sped_audit_runs,
  public.sped_findings,
  public.sped_profiles,
  public.sped_generation_runs,
  public.sped_transmissions,
  public.sped_normalization_runs
to service_role;

commit;
