-- 0048 — Responsável pelo certificado e escopo da autorização da busca automática.
--
-- A busca automática só pode ser autorizada pelo perfil que cadastrou o
-- certificado no cofre (uploaded_by) ou por perfis com quem ele o compartilhou
-- (profile_certificates). O perfil ADM não recebe autorização implícita.
begin;

alter table public.company_certificates
  add column if not exists uploaded_by uuid references public.profiles(id) on delete set null;

create index if not exists idx_company_certificates_uploaded_by
  on public.company_certificates (uploaded_by);

-- Backfill 1: histórico de ações (quem cadastrou/reenviou o certificado).
update public.company_certificates cc
   set uploaded_by = (
     select ah.actor_user_id
       from public.action_history ah
      where ah.company_id = cc.company_id
        and ah.action_code in ('CERT_CADASTRADO', 'CERT_REENVIADO')
        and ah.result = 'sucesso'
        and ah.actor_user_id is not null
      order by ah.created_at desc
      limit 1
   )
 where cc.uploaded_by is null;

-- Backfill 2: sem histórico, usa o Gestor responsável pela empresa.
update public.company_certificates cc
   set uploaded_by = (
     select cm.user_id
       from public.company_members cm
       join public.profiles p on p.id = cm.user_id
      where cm.company_id = cc.company_id
        and p.role = 'gestor'
      order by cm.created_at asc, cm.user_id
      limit 1
   )
 where cc.uploaded_by is null;

-- Backfill 3: sem Gestor, usa o Admin membro da empresa (certificados legados).
update public.company_certificates cc
   set uploaded_by = (
     select cm.user_id
       from public.company_members cm
       join public.profiles p on p.id = cm.user_id
      where cm.company_id = cc.company_id
        and p.role = 'admin'
      order by cm.created_at asc, cm.user_id
      limit 1
   )
 where cc.uploaded_by is null;

-- Backfill 4: sem Admin/Gestor, usa o único membro da empresa (legado).
update public.company_certificates cc
   set uploaded_by = (
     select cm.user_id
       from public.company_members cm
      where cm.company_id = cc.company_id
      order by cm.created_at asc, cm.user_id
      limit 1
   )
 where cc.uploaded_by is null
   and (
     select count(*)
       from public.company_members cm
      where cm.company_id = cc.company_id
   ) = 1;

-- Desativa autorizações antigas de perfis sem vínculo com o dono do certificado.
update public.document_sync_schedules s
   set enabled = false,
       pause_reason = 'Certificado não compartilhado com este perfil',
       updated_at = now()
  from public.company_certificates cc
 where s.company_id = cc.company_id
   and s.enabled = true
   and s.owner_user_id is not null
   and cc.uploaded_by is not null
   and s.owner_user_id <> cc.uploaded_by
   and not exists (
     select 1
       from public.profile_certificates pc
      where pc.company_id = s.company_id
        and pc.user_id = s.owner_user_id
        and (pc.created_by is null or pc.created_by = cc.uploaded_by)
   );

update public.document_sync_configs cfg
   set enabled = false,
       next_run_at = null,
       cycle_started_at = null,
       last_blocked_reason = 'Certificado não compartilhado com este perfil',
       updated_at = now()
  from public.company_certificates cc
 where cfg.company_id = cc.company_id
   and cfg.enabled = true
   and cc.uploaded_by is not null
   and cfg.owner_user_id <> cc.uploaded_by
   and not exists (
     select 1
       from public.profile_certificates pc
      where pc.company_id = cfg.company_id
        and pc.user_id = cfg.owner_user_id
        and (pc.created_by is null or pc.created_by = cc.uploaded_by)
   );

commit;
