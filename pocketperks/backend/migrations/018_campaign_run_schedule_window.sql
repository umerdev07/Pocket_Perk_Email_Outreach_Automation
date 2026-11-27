-- Store the schedule chosen for each campaign run independently from its
-- reusable campaign template. This lets each imported batch receive a current,
-- capacity-aware start and end window without changing a template used by
-- other runs.
alter table public.campaign_runs
  add column if not exists schedule_start_at timestamptz;

create index if not exists campaign_runs_schedule_window_idx
  on public.campaign_runs(schedule_start_at, schedule_end_at)
  where schedule_start_at is not null or schedule_end_at is not null;
