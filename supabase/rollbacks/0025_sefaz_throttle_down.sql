-- 0025_sefaz_throttle_down.sql
begin;

drop policy if exists sefaz_throttle_state_select on public.sefaz_throttle_state;
drop table if exists public.sefaz_throttle_state;

alter table public.document_sync_schedules drop column if exists pause_reason;
alter table public.company_certificates drop column if exists fingerprint_sha256;

commit;
