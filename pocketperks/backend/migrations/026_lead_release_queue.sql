-- Existing campaigns keep their original reservation and provider schedule.
alter table public.campaign_runs add column paced_release boolean not null default false;
create table public.lead_release_queue (
    run_id uuid not null references public.campaign_runs(id) on delete cascade,
    lead_id uuid not null references public.leads(id) on delete cascade,
    queue_order bigserial unique not null,
    release_day date,
    primary key (run_id,lead_id)
);
create index lead_release_waiting on public.lead_release_queue(queue_order) where release_day is null;
create index lead_release_booked on public.lead_release_queue(release_day) where release_day is not null;
update public.campaigns set sending_days=array[1,2,3,4,5]::smallint[]
where template_category='custom:all-businesses';

-- Count distinct observed UK working days when the provider reports slow ramp.
create table public.release_inbox_budget (
    email text primary key, last_seen date not null, observed_days integer not null
);
