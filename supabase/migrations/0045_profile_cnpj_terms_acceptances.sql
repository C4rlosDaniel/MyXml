-- ==========================================================================
-- 0045 - CNPJ no perfil + aceite de termos/licenças (imutável, auditável)
-- ==========================================================================
begin;

alter table public.profiles
  add column if not exists cnpj_responsavel text;

comment on column public.profiles.cnpj_responsavel is
  'CNPJ (somente dígitos) da empresa que o usuário representa/responde. Obrigatório para gestor/contador.';

create table if not exists public.terms_acceptances (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  user_id uuid references public.profiles(id) on delete set null,
  user_email text not null,
  user_role text not null,
  user_name text,
  accepted_name text not null,
  accepted_cnpj text not null,
  profile_cnpj text,
  term_version text not null,
  term_hash text not null,
  term_title text not null,
  ip_address text,
  user_agent text,
  license_id uuid references public.licenses(id) on delete set null,
  source text not null default 'web'
);

comment on table public.terms_acceptances is
  'Aceites de Termos/Licença/Privacidade/DPA. Registro de prova: não apagar no fluxo normal; exclusão apenas por ADM via API protegida.';

create index if not exists idx_terms_acceptances_user on public.terms_acceptances (user_id, created_at desc);
create index if not exists idx_terms_acceptances_version on public.terms_acceptances (term_version);
create index if not exists idx_terms_acceptances_cnpj on public.terms_acceptances (accepted_cnpj);
create index if not exists idx_terms_acceptances_created on public.terms_acceptances (created_at desc);

alter table public.terms_acceptances enable row level security;
revoke all on public.terms_acceptances from anon, authenticated;
grant select, insert, delete on public.terms_acceptances to service_role;

commit;
