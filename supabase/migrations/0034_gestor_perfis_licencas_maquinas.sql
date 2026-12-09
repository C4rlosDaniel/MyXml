-- ==========================================================================
-- 0034 — Perfil GESTOR, licenças com código, permissões e vínculo à máquina.
--
-- Aditiva e compatível com os perfis ADM/CONTADOR existentes:
--   * role 'gestor';
--   * limite de contadores por gestor;
--   * relação gestor -> contadores (profiles.created_by);
--   * permissões granulares do contador (profiles.permissions);
--   * vínculo contador <-> certificados/empresas (profile_certificates);
--   * códigos de licença (hash, status, auditoria);
--   * máquinas vinculadas (hash do identificador, status, auditoria);
--   * credenciais WebAuthn/Passkey.
--
-- Nenhum dado existente é removido. Usuários antigos ficam com
-- device_binding_required=false e permissions=null (acesso legado).
-- ==========================================================================

begin;

-- --------------------------------------------------------------------------
-- 1) Papéis e novos campos de perfil
-- --------------------------------------------------------------------------

-- Remove qualquer check antigo que restrinja o papel (nomes variam entre
-- versões do schema), depois recria com o papel gestor.
do $$
declare
  c record;
begin
  for c in
    select conname
      from pg_constraint
     where conrelid = 'public.profiles'::regclass
       and contype = 'c'
       and pg_get_constraintdef(oid) ilike '%role%'
  loop
    execute format('alter table public.profiles drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.profiles
  add constraint profiles_role_check
  check (role in ('admin', 'gestor', 'contador'));

do $$
declare
  c record;
begin
  for c in
    select conname
      from pg_constraint
     where conrelid = 'public.company_members'::regclass
       and contype = 'c'
       and pg_get_constraintdef(oid) ilike '%role%'
  loop
    execute format('alter table public.company_members drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.company_members
  add constraint company_members_role_check
  check (role in ('admin', 'gestor', 'contador'));

alter table public.profiles
  add column if not exists created_by uuid references public.profiles(id) on delete set null,
  add column if not exists max_contadores integer not null default 0,
  add column if not exists permissions jsonb,
  add column if not exists device_binding_required boolean not null default false;

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'profiles_max_contadores_check'
  ) then
    alter table public.profiles
      add constraint profiles_max_contadores_check check (max_contadores >= 0);
  end if;
end $$;

create index if not exists idx_profiles_created_by on public.profiles (created_by);
create index if not exists idx_profiles_role on public.profiles (role);

-- Usuários legados continuam entrando sem pedir código de licença.
update public.profiles
   set device_binding_required = false
 where device_binding_required is null;

-- --------------------------------------------------------------------------
-- 2) Vínculo Contador <-> certificados/empresas
-- --------------------------------------------------------------------------

create table if not exists public.profile_certificates (
  user_id    uuid not null references public.profiles(id) on delete cascade,
  company_id uuid not null references public.companies(id) on delete cascade,
  created_by uuid references public.profiles(id) on delete set null,
  created_at timestamptz not null default now(),
  primary key (user_id, company_id)
);

create index if not exists idx_profile_certificates_company
  on public.profile_certificates (company_id);

alter table public.profile_certificates enable row level security;
revoke all on public.profile_certificates from anon, authenticated;
grant select, insert, update, delete on public.profile_certificates to service_role;

-- --------------------------------------------------------------------------
-- 3) Máquinas vinculadas e códigos de licença
-- --------------------------------------------------------------------------

create table if not exists public.user_machines (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  identifier_hash text not null,
  kind            text not null default 'cookie' check (kind in ('cookie', 'webauthn')),
  nickname        text,
  status          text not null default 'active' check (status in ('active', 'revoked')),
  bound_at        timestamptz not null default now(),
  last_seen_at    timestamptz,
  revoked_at      timestamptz,
  revoked_by      uuid references public.profiles(id) on delete set null,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (user_id, identifier_hash)
);

create index if not exists idx_user_machines_user
  on public.user_machines (user_id, status);

alter table public.user_machines enable row level security;
revoke all on public.user_machines from anon, authenticated;
grant select, insert, update, delete on public.user_machines to service_role;

create table if not exists public.license_codes (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  code_hash       text not null unique,
  status          text not null default 'disponivel'
                    check (status in ('disponivel', 'usado', 'revogado')),
  role_scope      text not null check (role_scope in ('gestor', 'contador')),
  generated_by    uuid references public.profiles(id) on delete set null,
  generated_at    timestamptz not null default now(),
  used_at         timestamptz,
  machine_id      uuid references public.user_machines(id) on delete set null,
  failed_attempts integer not null default 0,
  locked_until    timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);

create index if not exists idx_license_codes_user
  on public.license_codes (user_id, status, generated_at desc);

alter table public.license_codes enable row level security;
revoke all on public.license_codes from anon, authenticated;
grant select, insert, update, delete on public.license_codes to service_role;

-- --------------------------------------------------------------------------
-- 4) WebAuthn / Passkey
-- --------------------------------------------------------------------------

create table if not exists public.webauthn_challenges (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references public.profiles(id) on delete cascade,
  challenge   text not null,
  kind        text not null check (kind in ('registration', 'authentication')),
  expires_at  timestamptz not null,
  created_at  timestamptz not null default now()
);

create index if not exists idx_webauthn_challenges_user
  on public.webauthn_challenges (user_id, kind, expires_at desc);

alter table public.webauthn_challenges enable row level security;
revoke all on public.webauthn_challenges from anon, authenticated;
grant select, insert, update, delete on public.webauthn_challenges to service_role;

create table if not exists public.webauthn_credentials (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  machine_id      uuid references public.user_machines(id) on delete set null,
  credential_id   text not null unique,
  public_key      text not null,
  sign_count      bigint not null default 0,
  transports      text,
  aaguid          text,
  nickname        text,
  created_at      timestamptz not null default now(),
  last_used_at    timestamptz
);

create index if not exists idx_webauthn_credentials_user
  on public.webauthn_credentials (user_id);

alter table public.webauthn_credentials enable row level security;
revoke all on public.webauthn_credentials from anon, authenticated;
grant select, insert, update, delete on public.webauthn_credentials to service_role;

-- --------------------------------------------------------------------------
-- 5) Auditoria de licença / vínculo
-- --------------------------------------------------------------------------

create table if not exists public.license_audit_events (
  id          uuid primary key default gen_random_uuid(),
  event_type  text not null check (event_type in (
                'code_generated', 'code_used', 'code_failed',
                'machine_bound', 'machine_unbound',
                'webauthn_registered', 'webauthn_authenticated'
              )),
  user_id     uuid references public.profiles(id) on delete set null,
  actor_id    uuid references public.profiles(id) on delete set null,
  code_id     uuid references public.license_codes(id) on delete set null,
  machine_id  uuid references public.user_machines(id) on delete set null,
  ip          text,
  user_agent  text,
  detail      jsonb,
  created_at  timestamptz not null default now()
);

create index if not exists idx_license_audit_user
  on public.license_audit_events (user_id, created_at desc);

alter table public.license_audit_events enable row level security;
revoke all on public.license_audit_events from anon, authenticated;
grant select, insert on public.license_audit_events to service_role;

-- --------------------------------------------------------------------------
-- 6) Trigger: aceitar gestor na criação de usuário
-- --------------------------------------------------------------------------

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  user_role text := coalesce(new.raw_user_meta_data->>'role', 'contador');
begin
  if user_role not in ('admin', 'gestor', 'contador') then
    user_role := 'contador';
  end if;

  insert into public.profiles (id, full_name, role, email)
  values (
    new.id,
    coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)),
    user_role,
    new.email
  )
  on conflict (id) do nothing;

  insert into public.licenses (user_id, status)
  values (new.id, case when user_role = 'admin' then 'ativo' else 'pendente' end)
  on conflict (user_id) do nothing;

  return new;
end;
$$;

-- A RPC antiga continua disponível, mas passa a aceitar gestor.
create or replace function public.create_user_licenca(
  p_full_name text,
  p_email text,
  p_password text,
  p_role text,
  p_days integer
)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions, auth, vault
as $$
declare
  v_admin_id    uuid := auth.uid();
  v_user_id     uuid;
  v_valid_until timestamptz;
  v_key         text;
  v_email       text;
  v_result      jsonb;
begin
  if coalesce(public.current_role(), '') <> 'admin' then
    raise exception 'Você não tem permissão para criar usuários.' using errcode = '42501';
  end if;

  if p_full_name is null or length(trim(p_full_name)) < 2 then
    raise exception 'Informe o nome do usuário.' using errcode = '22023';
  end if;

  if p_email is null or p_email !~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$' then
    raise exception 'E-mail inválido.' using errcode = '22023';
  end if;

  if p_password is null or length(p_password) < 6 then
    raise exception 'A senha deve ter pelo menos 6 caracteres.' using errcode = '22023';
  end if;

  if p_role not in ('admin', 'gestor', 'contador') then
    raise exception 'Perfil inválido.' using errcode = '22023';
  end if;

  if p_days is null or p_days < 0 then
    raise exception 'Prazo inválido.' using errcode = '22023';
  end if;

  v_email := lower(trim(p_email));

  if exists (select 1 from auth.users where lower(email) = v_email) then
    raise exception 'Já existe um usuário com este e-mail.' using errcode = '23505';
  end if;

  v_user_id := gen_random_uuid();
  v_valid_until := case
    when p_days = 0 then null
    else now() + make_interval(days => p_days)
  end;

  insert into auth.users (
    id, instance_id, is_sso_user, is_anonymous, aud, role, email,
    encrypted_password, email_confirmed_at,
    email_change, phone_change, recovery_token, confirmation_token,
    email_change_token_new, reauthentication_token, email_change_token_current,
    phone_change_token,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at
  )
  values (
    v_user_id, '00000000-0000-0000-0000-000000000000', false, false,
    'authenticated', 'authenticated', v_email,
    extensions.crypt(p_password, extensions.gen_salt('bf', 10)), now(),
    '', '', '', '', '', '', '', '',
    '{"provider":"email","providers":["email"]}'::jsonb,
    jsonb_build_object('role', p_role, 'full_name', trim(p_full_name)),
    now(), now()
  );

  -- Identidade "email": sem ela o GoTrue recusa login por senha.
  insert into auth.identities (
    id, user_id, identity_data, provider, provider_id,
    last_sign_in_at, created_at, updated_at
  )
  values (
    gen_random_uuid(),
    v_user_id,
    jsonb_build_object(
      'sub', v_user_id::text,
      'email', v_email,
      'email_verified', true,
      'provider', 'email',
      'name', trim(p_full_name)
    ),
    'email',
    v_email,
    now(), now(), now()
  );

  update public.licenses
     set status       = 'ativo',
         valid_until  = v_valid_until,
         activated_by = v_admin_id,
         updated_at   = now()
   where user_id = v_user_id;

  v_key := (select decrypted_secret from vault.decrypted_secrets
             where name = 'myxml_license_password_key');

  if v_key is not null then
    insert into public.license_passwords (license_id, password_enc)
    select l.id, encode(extensions.pgp_sym_encrypt(p_password, v_key), 'base64')
      from public.licenses l
     where l.user_id = v_user_id;
  end if;

  select jsonb_build_object(
           'id', l.id,
           'user_id', l.user_id,
           'status', l.status,
           'valid_until', l.valid_until,
           'activated_by', l.activated_by,
           'created_at', l.created_at,
           'updated_at', l.updated_at,
           'profiles', jsonb_build_object('full_name', p_full_name, 'email', p_email)
         )
    into v_result
    from public.licenses l
    join public.profiles p on p.id = l.user_id
   where l.user_id = v_user_id;

  return v_result;
end;
$$;

revoke all on function public.create_user_licenca(text, text, text, text, integer) from public;
grant execute on function public.create_user_licenca(text, text, text, text, integer) to authenticated;

commit;
