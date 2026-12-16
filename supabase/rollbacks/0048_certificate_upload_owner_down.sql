-- 0048_certificate_upload_owner_down.sql
-- Remove o vínculo de responsável pelo upload do certificado.
begin;

drop index if exists public.idx_company_certificates_uploaded_by;

alter table public.company_certificates
  drop column if exists uploaded_by;

commit;
