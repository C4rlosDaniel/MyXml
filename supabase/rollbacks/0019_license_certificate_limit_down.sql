-- Rollback de 0019_license_certificate_limit.sql
alter table public.licenses drop column if exists max_certificados_empresas;
