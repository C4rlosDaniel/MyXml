-- ==========================================================================
-- MyXml — campos exigidos pelo GoTrue no insert direto em auth.users.
-- instance_id e tokens devem existir (string vazia), nao NULL, senao o login
-- por senha retorna "Invalid login credentials".
-- ==========================================================================

update auth.users set
  instance_id = '00000000-0000-0000-0000-000000000000',
  email_change = '', phone_change = '', recovery_token = '', confirmation_token = '',
  email_change_token_new = '', reauthentication_token = '', email_change_token_current = '',
  phone_change_token = ''
where instance_id is null;
-- ==========================================================================
-- MyXml — provider_id da identidade de e-mail deve ser o e-mail.
-- Corrige o login dos usuarios criados pela RPC (GoTrue procura por provider_id
-- = e-mail quando usa grant_type=password).
-- ==========================================================================

update auth.identities
   set provider_id = (select u.email from auth.users u where u.id = auth.identities.user_id)
 where provider = 'email'
   and provider_id = user_id::text;
-- ==========================================================================
-- MyXml — login por senha exige linha em auth.identities.
--
-- Usuários criados pela RPC (insert direto em auth.users) não tinham identidade
-- "email", e o GoTrue respondia "Invalid login credentials" mesmo com a senha
-- correta e o hash bcrypt válido.
-- ==========================================================================

-- Corrige usuários já criados por essa via.
insert into auth.identities (
  id,
  user_id,
  identity_data,
  provider,
  provider_id,
  last_sign_in_at,
  created_at,
  updated_at
)
select
  gen_random_uuid(),
  u.id,
  jsonb_build_object(
    'sub', u.id::text,
    'email', u.email,
    'email_verified', true,
    'provider', 'email',
    'name', coalesce(p.full_name, split_part(u.email, '@', 1))
  ),
  'email',
  u.id::text,
  now(),
  now(),
  now()
from auth.users u
left join public.profiles p on p.id = u.id
where not exists (
  select 1 from auth.identities i
  where i.user_id = u.id and i.provider = 'email'
);

-- --------------------------------------------------------------------------
-- recria a RPC incluindo a identidade (contrato inalterado para o front).
-- --------------------------------------------------------------------------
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

  if p_role not in ('admin', 'contador') then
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

  insert into public.license_passwords (license_id, password_enc)
  select l.id, encode(extensions.pgp_sym_encrypt(p_password, v_key), 'base64')
    from public.licenses l
   where l.user_id = v_user_id;

  select jsonb_build_object(
           'id', l.id,
           'user_id', l.user_id,
           'status', l.status,
           'valid_until', l.valid_until,
           'activated_by', l.activated_by,
           'created_at', l.created_at,
           'updated_at', l.updated_at,
           'profiles', jsonb_build_object('full_name', p.full_name, 'email', p.email)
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
