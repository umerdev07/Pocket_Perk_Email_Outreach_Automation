-- Preserve seven-step campaigns and their runs for history. On the next
-- backend startup, ensure_default_templates creates a new five-step template.
update public.campaigns
set template_category = 'custom:all-businesses:legacy-seven-step'
where template_category = 'custom:all-businesses'
  and total_emails <> 5;

-- New manually created campaigns also default to UK civil time. Existing
-- campaigns and already scheduled Instantly runs retain their stored timezone.
alter table public.campaigns
  alter column timezone set default 'Europe/London';
