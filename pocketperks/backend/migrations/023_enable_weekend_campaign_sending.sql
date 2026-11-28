-- Temporarily include Saturday and Sunday in every campaign schedule.
-- Instantly schedule day numbering is Sunday=0 through Saturday=6.
alter table public.campaigns
  alter column sending_days set default array[0,1,2,3,4,5,6]::smallint[];

update public.campaigns
set sending_days = array(
  select distinct day
  from unnest(sending_days || array[0,6]::smallint[]) as days(day)
  order by day
)::smallint[]
where not (sending_days @> array[0,6]::smallint[]);
