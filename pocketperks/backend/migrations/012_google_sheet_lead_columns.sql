alter table public.leads
  add column if not exists contact_role text,
  add column if not exists lead_source_url text,
  add column if not exists legal_form_subscriber_type text,
  add column if not exists personalization_evidence text;
