-- ============================================================
-- Demonstração em PRODUÇÃO (somente testes)
-- Usuário: demonstracao@myxml.com.br / 123456 — papel admin
-- Cria também uma EMPRESA FICTÍCIA separada, sem alterar o admin real.
-- ============================================================

create extension if not exists pgcrypto;

-- 1) Usuário no Supabase Auth (senha fraca, apenas para demonstração)
insert into auth.users (
  instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
  raw_user_meta_data, created_at, updated_at,
  confirmation_token, recovery_token, email_change_token_new, email_change
)
select
  '00000000-0000-0000-0000-000000000000'::uuid,
  gen_random_uuid(),
  'authenticated',
  'authenticated',
  'demonstracao@myxml.com.br',
  crypt('123456', gen_salt('bf')),
  now(),
  jsonb_build_object(
    'role', 'admin',
    'full_name', 'Usuario Demonstracao'
  ),
  now(),
  now(),
  '', '', '', ''
where not exists (
  select 1 from auth.users where email = 'demonstracao@myxml.com.br'
);

-- 2) Identidade de e-mail (necessária para o login com senha)
insert into auth.identities (
  id, user_id, provider_id, identity_data, provider,
  last_sign_in_at, created_at, updated_at
)
select
  gen_random_uuid(),
  u.id,
  u.email,
  jsonb_build_object('sub', u.id::text, 'email', u.email, 'email_verified', true),
  'email',
  now(), now(), now()
from auth.users u
where u.email = 'demonstracao@myxml.com.br'
  and not exists (
    select 1 from auth.identities i
    where i.user_id = u.id and i.provider = 'email'
  );

-- 3) Garante perfil admin e licença ativa (o trigger já cria ambos)
update public.profiles
  set role = 'admin', full_name = 'Usuario Demonstracao'
  where id = (select id from auth.users where email = 'demonstracao@myxml.com.br');

update public.licenses
  set status = 'ativo', valid_until = null, updated_at = now()
  where user_id = (select id from auth.users where email = 'demonstracao@myxml.com.br');

-- 4) Empresa fictícia separada (CNPJ claramente inválido)
insert into public.companies (id, cnpj, razao_social, nome_exibicao, cert_validade)
values (
  '22222222-2222-2222-2222-222222222222',
  '00000000000191',
  'Empresa Ficticia Demonstracao Ltda',
  'DEMO - Empresa Ficticia',
  '2027-01-01T00:00:00Z'
)
on conflict (id) do nothing;

insert into public.company_members (company_id, user_id, role)
select c.id, u.id, 'admin'
from public.companies c, auth.users u
where c.id = '22222222-2222-2222-2222-222222222222'
  and u.email = 'demonstracao@myxml.com.br'
  and not exists (
    select 1 from public.company_members cm
    where cm.company_id = c.id and cm.user_id = u.id
  );

-- 5) Notas fictícias para o dashboard de demonstração
insert into public.notes (
  company_id, chave, numero, serie, modelo, emitida_em, valor, situacao, client_name
)
select
  '22222222-2222-2222-2222-222222222222',
  n.chave, n.numero, '1', '65',
  n.emitida_em::timestamptz, n.valor, n.situacao, n.client_name
from (values
  ('00000000000000000000000000000000000000000001', '001', '2026-11-20T10:15:00', 120.50, 'autorizada', 'Cliente Ficticio A'),
  ('00000000000000000000000000000000000000000002', '002', '2026-11-19T16:40:00', 89.90,  'autorizada', 'Cliente Ficticio B'),
  ('00000000000000000000000000000000000000000003', '003', '2026-11-18T09:05:00', 350.00, 'rejeitada',  'Cliente Ficticio C')
) as n(chave, numero, emitida_em, valor, situacao, client_name)
where not exists (
  select 1 from public.notes x where x.chave = n.chave
);

-- ============================================================
-- REMOÇÃO (descomente quando não quiser mais os dados de demo)
-- delete from public.notes where company_id = '22222222-2222-2222-2222-222222222222';
-- delete from public.companies where id = '22222222-2222-2222-2222-222222222222';
-- delete from auth.users where email = 'demonstracao@myxml.com.br';
-- (profiles, licenses, company_members e identities são removidos por cascata)
-- ============================================================
