-- Keep the reusable generic campaign available on every UK calendar day.
update public.campaigns
set sending_days=array[0,1,2,3,4,5,6]::smallint[]
where template_category='custom:all-businesses';
