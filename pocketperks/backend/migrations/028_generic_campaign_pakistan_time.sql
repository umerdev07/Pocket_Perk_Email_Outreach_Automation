-- Move only future, unsent generic runs to 09:00 Pakistan time on their
-- previously selected local start date. Sent or active runs keep their timing.
update public.campaign_runs r
set schedule_start_at = (
    ((r.schedule_start_at at time zone c.timezone)::date + c.daily_send_start)
    at time zone 'Asia/Karachi'
)
from public.campaigns c
where c.id = r.campaign_id
  and c.template_category = 'custom:all-businesses'
  and r.schedule_start_at > now()
  and not exists (
      select 1 from public.personalized_emails pe
      where pe.run_id = r.id and pe.sent_at is not null
  )
  and not exists (
      select 1 from public.instantly_campaign_mappings m
      where m.run_id = r.id and m.status in ('active', 'launching', 'scheduled')
  );

update public.campaigns
set timezone = 'Asia/Karachi'
where template_category = 'custom:all-businesses';

alter table public.campaigns
alter column timezone set default 'Asia/Karachi';
