-- Human approval of the final personalized email queues the automatic
-- category run for Instantly sync. The worker keeps it inactive until every
-- automatic email for every lead has been approved.
create or replace function public.enqueue_instantly_sync_for_reviewed_email()
returns trigger language plpgsql security definer set search_path = pg_catalog, public as $$
begin
  if new.status = 'queued'
     and old.status is distinct from new.status
     and exists(select 1 from public.campaign_runs r
                where r.id = new.run_id and r.status = 'completed') then
    insert into public.background_jobs(queue_name, payload)
    values ('instantly_sync', jsonb_build_object('run_id', new.run_id));
  end if;
  return new;
end;
$$;

revoke all on function public.enqueue_instantly_sync_for_reviewed_email() from public;
