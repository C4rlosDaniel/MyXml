-- 0028_sync_schedules_per_user.sql
-- Isola autorizacao de busca automatica por usuario + empresa/certificado.
begin;

-- Remove duplicidades antigas por (company_id, document_type), mantendo a mais recente.
with ranked as (
  select id,
         row_number() over (
           partition by company_id, document_type
           order by updated_at desc nulls last, created_at desc nulls last, id desc
         ) as rn
  from public.document_sync_schedules
  where company_id is not null
)
delete from public.document_sync_schedules s
using ranked r
where s.id = r.id and r.rn > 1;

-- Garante owner_user_id quando possivel (legado): nao inventa usuario.
-- Indice unico por usuario+empresa+tipo para permitir perfis isolados.
create unique index if not exists uq_sync_schedules_user_company_type
  on public.document_sync_schedules (owner_user_id, company_id, document_type)
  where owner_user_id is not null and company_id is not null;

-- Mantem indice de apoio para consultas por empresa/tipo.
create index if not exists idx_sync_schedules_company_type
  on public.document_sync_schedules (company_id, document_type);

commit;
