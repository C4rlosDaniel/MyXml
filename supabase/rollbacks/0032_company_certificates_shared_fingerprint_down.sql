-- Rollback: restaurar unicidade apenas se não houver certificado compartilhado.
-- Falha sem remover dados se duas empresas já usam o mesmo fingerprint.
begin;

drop index if exists public.idx_company_certificates_fingerprint;

create unique index if not exists uq_company_certificates_fingerprint
  on public.company_certificates (fingerprint_sha256)
  where fingerprint_sha256 is not null;

commit;
