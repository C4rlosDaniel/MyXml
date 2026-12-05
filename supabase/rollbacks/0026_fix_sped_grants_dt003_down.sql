-- Rollback 0026 (somente se necessário). Restaura grants amplos anteriores (não recomendado).
begin;
grant select, insert, update, delete, references, trigger, truncate on table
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
to anon, authenticated;
commit;
