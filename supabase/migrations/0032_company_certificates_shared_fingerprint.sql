-- Permitir o mesmo certificado A1 em matriz/filial ou outras empresas da mesma raiz.
-- O certificado autentica; CNPJ da nota é verificado contra CNPJ da empresa antes de gravar.
begin;

drop index if exists public.uq_company_certificates_fingerprint;

create index if not exists idx_company_certificates_fingerprint
  on public.company_certificates (fingerprint_sha256)
  where fingerprint_sha256 is not null;

commit;
