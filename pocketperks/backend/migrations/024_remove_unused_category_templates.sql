-- Remove obsolete auto-generated category templates only when no campaign run
-- or reply references them. Keep history-backed campaigns available for audit.
create temporary table pocketperks_obsolete_templates on commit drop as
select c.id
  from public.campaigns c
 where c.template_category is not null
   and c.template_category <> 'custom:all-businesses'
   and c.name like '% · PocketPerks automatic template'
   and not exists (
     select 1 from public.campaign_runs r where r.campaign_id = c.id
   )
   and not exists (
     select 1 from public.replies rep where rep.campaign_id = c.id
   );

delete from public.generic_drafts d
 using public.campaign_steps s, pocketperks_obsolete_templates old
 where d.step_id = s.id and s.campaign_id = old.id;

delete from public.campaign_steps s
 using pocketperks_obsolete_templates old
 where s.campaign_id = old.id;

delete from public.campaigns c
 using pocketperks_obsolete_templates old
 where c.id = old.id;

-- Enforce the requested sequence on the remaining shared template:
-- Email 2 waits three days; Emails 3–7 wait one day each.
update public.campaign_steps s
   set delay_minutes = case s.step_number when 1 then 0 when 2 then 4320 else 1440 end,
       delay_days = case s.step_number when 1 then 0 when 2 then 3 else 1 end
  from public.campaigns c
 where c.id = s.campaign_id
   and c.template_category = 'custom:all-businesses'
   and s.step_number between 1 and 7;
