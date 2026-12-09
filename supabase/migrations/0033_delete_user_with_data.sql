-- 0033_delete_user_with_data.sql
-- Adiciona opcao de apagar tambem os dados (empresas sem outros membros + arquivos).
-- Mantem assinatura antiga por compatibilidade (default false).

create or replace function public.apagar_usuario_licenca(
  p_license_id uuid,
  p_admin_password text,
  p_delete_data boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions, auth, storage
as $$
declare
  v_admin_id uuid := auth.uid();
  v_hash     text;
  v_user_id  uuid;
  v_company_id uuid;
  v_deleted_companies int := 0;
  v_deleted_objects int := 0;
begin
  if coalesce(public.current_role(), '') <> 'admin' then
    raise exception 'Voce nao tem permissao para apagar usuarios.' using errcode = '42501';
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
    raise exception 'Licenca nao encontrada.' using errcode = 'P0002';
  end if;

  if v_user_id = v_admin_id then
    raise exception 'Voce nao pode apagar o proprio usuario.' using errcode = '22023';
  end if;

  if coalesce(p_delete_data, false) then
    -- Empresas onde este usuario e membro e NAO ha outro membro.
    for v_company_id in
      select cm.company_id
      from public.company_members cm
      where cm.user_id = v_user_id
        and not exists (
          select 1 from public.company_members cm2
          where cm2.company_id = cm.company_id
            and cm2.user_id <> v_user_id
        )
    loop
      -- Remove arquivos do Storage (bucket documentos) desta empresa.
      -- Caminhos sao prefixados por company_id.
      delete from storage.objects
       where bucket_id = 'documentos'
         and (name = v_company_id::text or name like v_company_id::text || '/%');
      get diagnostics v_deleted_objects = row_count;

      -- Remove a empresa (cascades limpam dados fiscais, certificados, tags, SPED, etc.).
      delete from public.companies where id = v_company_id;
      if found then
        v_deleted_companies := v_deleted_companies + 1;
      end if;
    end loop;
  end if;

  -- Evita bloqueio de FK caso este usuario tenha atualizado system_settings.
  update public.system_settings set updated_by = null where updated_by = v_user_id;

  -- Cascade remove profiles, licencas, license_passwords e vinculos restantes.
  delete from auth.users where id = v_user_id;

  return jsonb_build_object(
    'message', case
      when coalesce(p_delete_data, false)
        then 'Usuario e dados relacionados removidos do sistema.'
      else 'Usuario removido do sistema.'
    end,
    'deleted_companies', v_deleted_companies
  );
end;
$$;

revoke all on function public.apagar_usuario_licenca(uuid, text, boolean) from public;
grant execute on function public.apagar_usuario_licenca(uuid, text, boolean) to authenticated;
