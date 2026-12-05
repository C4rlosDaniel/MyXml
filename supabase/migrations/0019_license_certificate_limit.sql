-- Limite de empresas com certificado por licença/conta (definido pelo admin).
alter table public.licenses
  add column if not exists max_certificados_empresas integer
  check (max_certificados_empresas is null or max_certificados_empresas >= 0);
