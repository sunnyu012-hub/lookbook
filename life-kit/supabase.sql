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
