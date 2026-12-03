-- Anonymous likes use a secret stored on the reader's device. Only its hash is stored.
create table public.brief_anonymous_likes (
  story_key text not null references public.brief_community_items(story_key) on delete cascade,
  browser_hash text not null check (browser_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz not null default now(),
  primary key (story_key, browser_hash)
);
create index brief_anonymous_likes_browser_idx on public.brief_anonymous_likes(browser_hash);
create index brief_anonymous_likes_created_idx on public.brief_anonymous_likes(created_at);
alter table public.brief_anonymous_likes enable row level security;
revoke all on public.brief_anonymous_likes from public, anon, authenticated;
grant all on public.brief_anonymous_likes to service_role;

create function public.brief_anonymous_like(p_story_key text, p_secret text, p_active boolean)
returns boolean language plpgsql security definer set search_path = '' as $$
declare browser_id text;
begin
  if p_secret is null or p_secret !~ '^[0-9a-f]{64}$' or p_active is null then
    raise exception 'Invalid like request';
  end if;
  if not exists (select 1 from public.brief_community_items where story_key = p_story_key) then
    raise exception 'Story is not registered';
  end if;
  browser_id := pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(p_secret, 'UTF8')), 'hex');
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(browser_id, 0));
  if p_active then
    perform pg_catalog.pg_advisory_xact_lock(6120301);
    if not exists (select 1 from public.brief_anonymous_likes where browser_hash = browser_id and story_key = p_story_key)
       and (select count(*) from public.brief_anonymous_likes where created_at > now() - interval '1 hour') >= 5000 then
      raise exception 'Please try again later';
    end if;
    if (select count(*) from public.brief_anonymous_likes where browser_hash = browser_id) >= 1000
       and not exists (select 1 from public.brief_anonymous_likes where browser_hash = browser_id and story_key = p_story_key) then
      raise exception 'Too many likes on this device';
    end if;
    insert into public.brief_anonymous_likes(story_key, browser_hash) values (p_story_key, browser_id)
      on conflict do nothing;
  else
    delete from public.brief_anonymous_likes where story_key = p_story_key and browser_hash = browser_id;
  end if;
  return p_active;
end $$;
revoke all on function public.brief_anonymous_like(text,text,boolean) from public, anon, authenticated;
grant execute on function public.brief_anonymous_like(text,text,boolean) to anon, authenticated, service_role;

-- The markets key carries the edition page total. The research key is a section on the same page.
create or replace function public.brief_community_metrics(p_keys text[])
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  report_day date := (now() at time zone 'Europe/Amsterdam')::date;
begin
  if coalesce(cardinality(p_keys), 0) > 250 then
    raise exception 'Too many story keys';
  end if;

  return coalesce((
    select jsonb_object_agg(i.story_key, jsonb_build_object(
      'page_views', page.page_views,
      'views', coalesce(t.views, 0),
      'shares', coalesce(t.shares, 0),
      'likes', (select count(*) from public.brief_community_likes l where l.story_key = i.story_key) +
               (select count(*) from public.brief_anonymous_likes a where a.story_key = i.story_key),
      'saves', (select count(*) from public.brief_community_saves s where s.story_key = i.story_key),
      'comments', (select count(*) from public.brief_community_comments c where c.story_key = i.story_key and c.status = 'published'),
      'reads', (select count(*) from public.brief_community_reads r where r.story_key = i.story_key and r.read_date >= current_date - 6),
      'liked', exists(select 1 from public.brief_community_likes l where l.story_key = i.story_key and l.user_id = auth.uid()),
      'saved', exists(select 1 from public.brief_community_saves s where s.story_key = i.story_key and s.user_id = auth.uid())
    ))
    from public.brief_community_items i
    left join public.brief_engagement_totals t using (story_key)
    left join lateral (
      select sum(c.total)::bigint as page_views
      from brief_measurement_private.daily_counts c
      where i.kind in ('news', 'research', 'culture', 'weekly_news')
        and i.url like 'https://brief.hamelberg-ai.com/%'
        and c.page_path = regexp_replace(
          split_part(split_part(substr(i.url, length('https://brief.hamelberg-ai.com') + 1), '#', 1), '?', 1),
          '/index[.]html$', '/'
        )
        and c.event = 'page_view'
        and c.day between report_day - 29 and report_day
      having sum(c.total) >= 3
    ) page on true
    where i.story_key = any(p_keys)
  ), '{}'::jsonb);
end;
$$;

revoke all on function public.brief_community_metrics(text[]) from public, anon, authenticated;
grant execute on function public.brief_community_metrics(text[]) to anon, authenticated, service_role;
notify pgrst, 'reload schema';
