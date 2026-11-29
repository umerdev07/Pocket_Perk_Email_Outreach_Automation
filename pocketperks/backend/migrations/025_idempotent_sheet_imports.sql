-- Identify exact n8n retries without treating a new payload under the same
-- source run ID as a replay. Existing/manual batches keep both fields NULL.
alter table public.lead_batches
  add column if not exists source_run_id text,
  add column if not exists source_payload_hash text;

do $$ begin
  if not exists (select 1 from pg_constraint where conname='lead_batches_source_identity_pair_check') then
    alter table public.lead_batches add constraint lead_batches_source_identity_pair_check
      check ((source_run_id is null) = (source_payload_hash is null));
  end if;
  if not exists (select 1 from pg_constraint where conname='lead_batches_source_payload_hash_check') then
    alter table public.lead_batches add constraint lead_batches_source_payload_hash_check
      check (source_payload_hash is null or source_payload_hash ~ '^[0-9a-f]{64}$');
  end if;
end $$;

create unique index if not exists lead_batches_source_identity_unique
  on public.lead_batches(source_run_id,source_payload_hash)
  where source_run_id is not null;
