-- 살림 키트: 기기 간 동기화용 테이블 (룩북과 같은 Supabase 프로젝트에서 한 번만 실행)
create table if not exists public.lifekit (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  data jsonb not null,
  version integer not null default 1,
  updated_at timestamptz not null default now()
);
alter table public.lifekit enable row level security;
drop policy if exists "lifekit_select_own" on public.lifekit;
drop policy if exists "lifekit_insert_own" on public.lifekit;
drop policy if exists "lifekit_update_own" on public.lifekit;
drop policy if exists "lifekit_delete_own" on public.lifekit;
create policy "lifekit_select_own" on public.lifekit for select using (auth.uid() = user_id);
create policy "lifekit_insert_own" on public.lifekit for insert with check (auth.uid() = user_id);
create policy "lifekit_update_own" on public.lifekit for update using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "lifekit_delete_own" on public.lifekit for delete using (auth.uid() = user_id);

create table if not exists public.lifekit_photos (
  id text primary key,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  data text not null,
  created_at timestamptz not null default now()
);
alter table public.lifekit_photos enable row level security;
drop policy if exists "lifekit_photos_own" on public.lifekit_photos;
create policy "lifekit_photos_own" on public.lifekit_photos for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
create table if not exists public.lifekit_shared (
  code text primary key,
  data jsonb not null default '{}'::jsonb,
  version integer not null default 1,
  updated_at timestamptz not null default now()
);
alter table public.lifekit_shared enable row level security;
create or replace function public.lifekit_shared_get(p_code text) returns jsonb
language sql security definer set search_path = public as $$
  select jsonb_build_object('data', data, 'version', version) from lifekit_shared where code = p_code
$$;
create or replace function public.lifekit_shared_put(p_code text, p_data jsonb, p_version integer) returns integer
language plpgsql security definer set search_path = public as $$
declare v integer;
begin
  if length(p_code) < 12 then raise exception 'bad code'; end if;
  insert into lifekit_shared(code, data, version) values (p_code, p_data, 1)
  on conflict (code) do update set data = excluded.data, version = lifekit_shared.version + 1, updated_at = now()
  where lifekit_shared.version = p_version
  returning version into v;
  return v;
end $$;
revoke all on function public.lifekit_shared_get(text) from public;
revoke all on function public.lifekit_shared_put(text, jsonb, integer) from public;
grant execute on function public.lifekit_shared_get(text) to anon, authenticated;
grant execute on function public.lifekit_shared_put(text, jsonb, integer) to anon, authenticated;
