-- ==========================================================================
-- MyXml — migra também "Apagar usuário" e "Ver senha" para o Supabase.
--
-- Mantém o mesmo contrato da antiga API FastAPI, mas com verificação da senha
-- do administrador direto no hash bcrypt do Auth e cofre de senha no Vault.
-- ==========================================================================

-- Chave simétrica usada para guardar a senha informada no cadastro.
do $$
begin
  if not exists (
    select 1 from vault.decrypted_secrets where name = 'myxml_license_password_key'
  ) then
    perform vault.create_secret(
      encode(extensions.gen_random_bytes(32), 'base64'),
      'myxml_license_password_key',
      'Chave pgp_sym das senhas criadas pelo painel MyXml'
    );
  end if;
end $$;

-- --------------------------------------------------------------------------
-- Criação de usuário: passa a guardar a senha no cofre (mesmo comportamento
-- da antiga API /licenses, que usava Fernet no backend Python).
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

  if exists (select 1 from auth.users where lower(email) = lower(trim(p_email))) then
    raise exception 'Já existe um usuário com este e-mail.' using errcode = '23505';
  end if;

  v_user_id := gen_random_uuid();
  v_valid_until := case
    when p_days = 0 then null
    else now() + make_interval(days => p_days)
  end;

  insert into auth.users (
    id, is_sso_user, is_anonymous, aud, role, email,
    encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at
  )
  values (
    v_user_id, false, false, 'authenticated', 'authenticated', lower(trim(p_email)),
    extensions.crypt(p_password, extensions.gen_salt('bf', 10)), now(),
    '{"provider":"email","providers":["email"]}'::jsonb,
    jsonb_build_object('role', p_role, 'full_name', trim(p_full_name)),
    now(), now()
  );

  update public.licenses
     set status       = 'ativo',
         valid_until  = v_valid_until,
         activated_by = v_admin_id,
         updated_at   = now()
   where user_id = v_user_id;

  -- Cópia criptografada para o admin consultar depois (o Auth não devolve a senha).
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

-- --------------------------------------------------------------------------
-- Ver senha: exige a senha do admin e descriptografa o cofre.
-- --------------------------------------------------------------------------
create or replace function public.ver_senha_usuario(
  p_license_id uuid,
  p_admin_password text
)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions, auth, vault
as $$
declare
  v_admin_id uuid := auth.uid();
  v_hash     text;
  v_user_id  uuid;
  v_enc      text;
  v_key      text;
  v_senha    text;
begin
  if coalesce(public.current_role(), '') <> 'admin' then
    raise exception 'Você não tem permissão para consultar senhas.' using errcode = '42501';
  end if;

  if p_admin_password is null or length(p_admin_password) = 0 then
    raise exception 'Informe a senha do administrador.' using errcode = '22023';
  end if;

  select encrypted_password into v_hash from auth.users where id = v_admin_id;
  if v_hash is null or not extensions.crypt(p_admin_password, v_hash) = v_hash then
    raise exception 'Senha do administrador incorreta.' using errcode = '22023';
  end if;

  select user_id into v_user_id from public.licenses where id = p_license_id;
  if v_user_id is null then
    raise exception 'Licença não encontrada.' using errcode = 'P0002';
  end if;

  select password_enc into v_enc from public.license_passwords where license_id = p_license_id;
  if v_enc is null then
    raise exception 'Não há senha registrada para este usuário (conta criada antes deste recurso).'
      using errcode = 'P0002';
  end if;

  v_key := (select decrypted_secret from vault.decrypted_secrets
             where name = 'myxml_license_password_key');

  begin
    v_senha := extensions.pgp_sym_decrypt(decode(v_enc, 'base64'), v_key);
  exception when others then
    raise exception 'Não há senha registrada neste formato para este usuário.'
      using errcode = 'P0002';
  end;

  return jsonb_build_object('password', v_senha);
end;
$$;

-- --------------------------------------------------------------------------
-- Apagar usuário: cascade remove profiles, licenças e senhas do cofre.
-- --------------------------------------------------------------------------
create or replace function public.apagar_usuario_licenca(
  p_license_id uuid,
  p_admin_password text
)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions, auth
as $$
declare
  v_admin_id uuid := auth.uid();
  v_hash     text;
  v_user_id  uuid;
begin
  if coalesce(public.current_role(), '') <> 'admin' then
    raise exception 'Você não tem permissão para apagar usuários.' using errcode = '42501';
  end if;

  if p_admin_password is null or length(p_admin_password) = 0 then
    raise exception 'Informe a senha do administrador.' using errcode = '22023';
  end if;

  select encrypted_password into v_hash from auth.users where id = v_admin_id;
  if v_hash is null or not extensions.crypt(p_admin_password, v_hash) = v_hash then
    raise exception 'Senha do administrador incorreta.' using errcode = '22023';
  end if;

  select user_id into v_user_id from public.licenses where id = p_license_id;
  if v_user_id is null then
    raise exception 'Licença não encontrada.' using errcode = 'P0002';
  end if;

  if v_user_id = v_admin_id then
    raise exception 'Você não pode apagar o próprio usuário.' using errcode = '22023';
  end if;

  delete from auth.users where id = v_user_id;

  return jsonb_build_object('message', 'Usuário removido do sistema.');
end;
$$;

revoke all on function public.create_user_licenca(text, text, text, text, integer) from public;
grant execute on function public.create_user_licenca(text, text, text, text, integer) to authenticated;

revoke all on function public.ver_senha_usuario(uuid, text) from public;
grant execute on function public.ver_senha_usuario(uuid, text) to authenticated;

revoke all on function public.apagar_usuario_licenca(uuid, text) from public;
grant execute on function public.apagar_usuario_licenca(uuid, text) to authenticated;
