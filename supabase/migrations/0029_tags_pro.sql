-- 0029_tags_pro.sql
-- Etiquetas "profissionais": status, contador de uso, auditoria de aplicação,
-- mutação atômica via RPC e fila de jobs para aplicação em lote.
begin;

-- Etiquetas: status (inativar em vez de excluir), updated_at e contador de uso.
alter table public.tags
  add column if not exists status text not null default 'ativa'
    check (status in ('ativa', 'inativa')),
  add column if not exists updated_at timestamptz not null default now(),
  add column if not exists usage_count integer not null default 0;

-- Vínculos: quem aplicou e quando (auditoria no próprio vínculo).
alter table public.document_tags
  add column if not exists applied_by uuid null references public.profiles(id) on delete set null,
  add column if not exists applied_at timestamptz not null default now();

create index if not exists idx_document_tags_tag_id on public.document_tags (tag_id);
create index if not exists idx_tags_company_status on public.tags (company_id, status, name_normalized);

-- Contador de uso é derivado; trigger mantém consistente após insert/delete em lote.
create or replace function public.tags_refresh_usage_count()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  if tg_op = 'DELETE' then
    update public.tags
       set usage_count = (select count(*) from public.document_tags where tag_id = old.tag_id)
     where id = old.tag_id;
    return old;
  end if;
  update public.tags
     set usage_count = (select count(*) from public.document_tags where tag_id = new.tag_id)
   where id = new.tag_id;
  return new;
end;
$$;

drop trigger if exists trg_document_tags_usage on public.document_tags;
create trigger trg_document_tags_usage
  after insert or delete on public.document_tags
  for each row execute function public.tags_refresh_usage_count();

-- updated_at coerente nas edicoes (nome/cor/status).
create or replace function public.tags_touch_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists trg_tags_touch_updated_at on public.tags;
create trigger trg_tags_touch_updated_at
  before update on public.tags
  for each row execute function public.tags_touch_updated_at();

update public.tags t
   set usage_count = (select count(*) from public.document_tags d where d.tag_id = t.id);

-- Mutação atômica: uma única chamada RPC aplica/remove todas as etiquetas
-- e grava a auditoria somente para mudanças efetivas (idempotente).
create or replace function public.apply_document_tags(
  p_company_id uuid,
  p_items jsonb,
  p_add jsonb default '[]'::jsonb,
  p_remove jsonb default '[]'::jsonb,
  p_actor uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_item jsonb;
  v_tag_id text;
  v_added integer := 0;
  v_removed integer := 0;
  v_rows integer;
begin
  if exists (
    select 1 from jsonb_array_elements_text(coalesce(p_add, '[]'::jsonb)) as t(tag_id)
    where not exists (
      select 1 from public.tags g
      where g.id = t.tag_id::uuid and g.company_id = p_company_id and g.status = 'ativa'
    )
  ) then
    raise exception 'Etiqueta inexistente, inativa ou de outra empresa';
  end if;

  if exists (
    select 1 from jsonb_array_elements_text(coalesce(p_remove, '[]'::jsonb)) as t(tag_id)
    where not exists (
      select 1 from public.tags g where g.id = t.tag_id::uuid and g.company_id = p_company_id
    )
  ) then
    raise exception 'Etiqueta inexistente ou de outra empresa';
  end if;

  if coalesce(jsonb_array_length(p_items), 0) = 0 then
    return jsonb_build_object('added', 0, 'removed', 0, 'affected', 0);
  end if;

  for v_item in select * from jsonb_array_elements(p_items)
  loop
    for v_tag_id in select value from jsonb_array_elements_text(coalesce(p_add, '[]'::jsonb))
    loop
      insert into public.document_tags (company_id, document_type, document_key, tag_id, applied_by, applied_at)
      values (
        p_company_id,
        v_item->>'document_type',
        v_item->>'document_key',
        v_tag_id::uuid,
        p_actor,
        now()
      )
      on conflict (company_id, document_type, document_key, tag_id) do nothing;
      get diagnostics v_rows = row_count;
      if v_rows > 0 then
        v_added := v_added + 1;
        insert into public.document_tag_events
          (company_id, document_type, document_key, tag_id, tag_name, action, actor_user_id)
        select p_company_id, v_item->>'document_type', v_item->>'document_key', g.id, g.name, 'aplicada', p_actor
          from public.tags g where g.id = v_tag_id::uuid;
      end if;
    end loop;

    for v_tag_id in select value from jsonb_array_elements_text(coalesce(p_remove, '[]'::jsonb))
    loop
      delete from public.document_tags
      where company_id = p_company_id
        and document_type = v_item->>'document_type'
        and document_key = v_item->>'document_key'
        and tag_id = v_tag_id::uuid;
      get diagnostics v_rows = row_count;
      if v_rows > 0 then
        v_removed := v_removed + 1;
        insert into public.document_tag_events
          (company_id, document_type, document_key, tag_id, tag_name, action, actor_user_id)
        select p_company_id, v_item->>'document_type', v_item->>'document_key', g.id, g.name, 'removida', p_actor
          from public.tags g where g.id = v_tag_id::uuid;
      end if;
    end loop;
  end loop;

  return jsonb_build_object('added', v_added, 'removed', v_removed, 'affected', v_added + v_removed);
end;
$$;

revoke all on function public.apply_document_tags(uuid, jsonb, jsonb, jsonb, uuid) from anon, authenticated;
grant execute on function public.apply_document_tags(uuid, jsonb, jsonb, jsonb, uuid) to service_role;

-- Fila de rotulação em massa (350+ notas): o front envia filtro, não 350 ids.
create table if not exists public.tag_jobs (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references public.companies(id) on delete cascade,
  requested_by uuid null references public.profiles(id) on delete set null,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  action text not null default 'apply' check (action in ('apply', 'remove')),
  tag_ids_to_add jsonb not null default '[]'::jsonb,
  tag_ids_to_remove jsonb not null default '[]'::jsonb,
  document_ids jsonb null,
  filter jsonb null,
  exclude_ids jsonb not null default '[]'::jsonb,
  total integer not null default 0,
  processed integer not null default 0,
  affected integer not null default 0,
  error_message text null,
  created_at timestamptz not null default now(),
  started_at timestamptz null,
  finished_at timestamptz null
);

create index if not exists idx_tag_jobs_status_created on public.tag_jobs (status, created_at);
create index if not exists idx_tag_jobs_company on public.tag_jobs (company_id, created_at desc);

alter table public.tag_jobs enable row level security;
drop policy if exists tag_jobs_select on public.tag_jobs;
create policy tag_jobs_select on public.tag_jobs
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = tag_jobs.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.tag_jobs to authenticated;
grant select, insert, update, delete on public.tag_jobs to service_role;

commit;
