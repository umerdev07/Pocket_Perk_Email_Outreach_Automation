-- Earlier reply handling used the generic cancelled status. Preserve those
-- rows as reply-stopped tasks so they never appear as bounce cancellations.
update public.personalized_emails
set status='stopped_reply'
where status='cancelled'
  and lower(coalesce(send_error,'')) like 'stopped after recipient reply%';
