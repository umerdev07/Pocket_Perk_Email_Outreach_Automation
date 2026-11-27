-- Mark reusable category campaigns and prepare personalized email drafts as
-- soon as matching leads are imported. Draft-only runs must never enter the
-- Instantly synchronization queue.
alter table public.campaigns
  add column if not exists template_category text
    check (template_category is null or template_category in ('cafe', 'pub', 'salon'));

create unique index if not exists campaigns_one_template_per_category
  on public.campaigns(template_category) where template_category is not null;

alter table public.campaign_runs
  add column if not exists draft_only boolean not null default false,
  add column if not exists lead_category text;

create or replace function public.enqueue_instantly_sync_for_run()
returns trigger language plpgsql security definer set search_path = pg_catalog, public as $$
begin
  if new.status = 'completed'
     and not new.draft_only
     and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    insert into public.background_jobs(queue_name, payload)
    values ('instantly_sync', jsonb_build_object('run_id', new.id));
  end if;
  return new;
end;
$$;

revoke all on function public.enqueue_instantly_sync_for_run() from public;

create or replace function public.enqueue_instantly_sync_for_reviewed_email()
returns trigger language plpgsql security definer set search_path = pg_catalog, public as $$
begin
  if new.status = 'queued'
     and old.status is distinct from new.status
     and not exists(select 1 from public.campaign_runs r where r.id=new.run_id and r.draft_only) then
    insert into public.background_jobs(queue_name, payload)
    values ('instantly_sync', jsonb_build_object('run_id', new.run_id));
  end if;
  return new;
end;
$$;

revoke all on function public.enqueue_instantly_sync_for_reviewed_email() from public;
