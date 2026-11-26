-- ==========================================================================
-- MyXml — criação de usuários pelo painel sem depender da API FastAPI.
--
-- O botão "Gerar licença" chamava POST /licenses na API (Fly). Esta RPC faz o
-- mesmo serviço dentro do Supabase, usando SECURITY DEFINER apenas para gravar
-- no Auth (onde o browser não tem acesso). A permissão é validada pela role do
-- usuário logado via public.current_role() = 'admin'.
-- ==========================================================================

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
set search_path = public, extensions, auth
as $$
declare
  v_admin_id   uuid := auth.uid();
  v_user_id    uuid;
  v_valid_until timestamptz;
  v_result     jsonb;
begin
  -- Somente administradores autenticados podem criar usuários.
  if coalesce(public.current_role(), '') <> 'admin' then
    raise exception 'Você não tem permissão para criar usuários.'
      using errcode = '42501';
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

  -- O trigger handle_new_user (0001/0005) cria profile + licença.
  -- A senha é hashada com bcrypt, no mesmo formato usado pelo GoTrue.
  insert into auth.users (
    id,
    is_sso_user,
    is_anonymous,
    aud,
    role,
    email,
    encrypted_password,
    email_confirmed_at,
    raw_app_meta_data,
    raw_user_meta_data,
    created_at,
    updated_at
  )
  values (
    v_user_id,
    false,
    false,
    'authenticated',
    'authenticated',
    lower(trim(p_email)),
    crypt(p_password, gen_salt('bf', 10)),
    now(),
    '{"provider":"email","providers":["email"]}'::jsonb,
    jsonb_build_object('role', p_role, 'full_name', trim(p_full_name)),
    now(),
    now()
  );

  update public.licenses
     set status       = 'ativo',
         valid_until  = v_valid_until,
         activated_by = v_admin_id,
         updated_at   = now()
   where user_id = v_user_id;

  select jsonb_build_object(
           'id', l.id,
           'user_id', l.user_id,
           'status', l.status,
           'valid_until', l.valid_until,
           'activated_by', l.activated_by,
           'created_at', l.created_at,
           'updated_at', l.updated_at,
           'profiles', jsonb_build_object(
             'full_name', p.full_name,
             'email', p.email
           )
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
