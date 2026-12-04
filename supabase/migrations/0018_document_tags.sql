-- Etiquetas por documento fiscal (metadados) + auditoria de vínculos.
-- Chave de vínculo: (company_id, document_type, document_key).
-- document_key = chave de acesso (NF-e/NFC-e) ou identificador normalizado do documento.

create table if not exists public.tags (
  id              uuid primary key default gen_random_uuid(),
  company_id      uuid not null references public.companies(id) on delete cascade,
  name            text not null,
  name_normalized text not null,
  color           text,
  created_by      uuid references public.profiles(id) on delete set null,
  created_at      timestamptz not null default now(),
  constraint tags_name_not_blank check (char_length(trim(name)) > 0),
  constraint tags_color_hex check (color is null or color ~* '^#[0-9A-F]{6}$'),
  unique (company_id, name_normalized)
);

create table if not exists public.document_tags (
  company_id    uuid not null references public.companies(id) on delete cascade,
  document_type text not null check (document_type in ('nfce', 'nfe_recebida', 'nfe_emitida', 'nfse')),
  document_key  text not null,
  tag_id        uuid not null references public.tags(id) on delete cascade,
  created_by    uuid references public.profiles(id) on delete set null,
  created_at    timestamptz not null default now(),
  primary key (company_id, document_type, document_key, tag_id),
  constraint document_tags_key_not_blank check (char_length(trim(document_key)) > 0)
);

create table if not exists public.document_tag_events (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references public.companies(id) on delete cascade,
  document_type text not null check (document_type in ('nfce', 'nfe_recebida', 'nfe_emitida', 'nfse')),
  document_key  text not null,
  tag_id        uuid references public.tags(id) on delete set null,
  tag_name      text not null,
  action        text not null check (action in ('aplicada', 'removida')),
  actor_user_id uuid references public.profiles(id) on delete set null,
  created_at    timestamptz not null default now()
);

create index if not exists idx_tags_company on public.tags (company_id, created_at desc);
create index if not exists idx_document_tags_company_tag on public.document_tags (company_id, tag_id);
create index if not exists idx_document_tags_company_doc on public.document_tags (company_id, document_type, document_key);
create index if not exists idx_document_tag_events_company on public.document_tag_events (company_id, created_at desc);

alter table public.tags enable row level security;
alter table public.document_tags enable row level security;
alter table public.document_tag_events enable row level security;

drop policy if exists tags_select on public.tags;
create policy tags_select on public.tags
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = tags.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists document_tags_select on public.document_tags;
create policy document_tags_select on public.document_tags
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = document_tags.company_id and cm.user_id = auth.uid()
    )
  );

drop policy if exists document_tag_events_select on public.document_tag_events;
create policy document_tag_events_select on public.document_tag_events
  for select to authenticated
  using (
    public.current_role() = 'admin'
    or exists (
      select 1 from public.company_members cm
      where cm.company_id = document_tag_events.company_id and cm.user_id = auth.uid()
    )
  );

grant select on public.tags, public.document_tags, public.document_tag_events to authenticated;
grant select, insert, update, delete on public.tags, public.document_tags, public.document_tag_events to service_role;
