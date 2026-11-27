alter table public.personalized_emails
  drop constraint if exists personalized_emails_status_check;

alter table public.personalized_emails
  add constraint personalized_emails_status_check
  check (status in (
    'generated','pending_review','approved','rejected','queued','sent','sent_test',
    'failed','bounced','cancelled','stopped_reply'
  ));
