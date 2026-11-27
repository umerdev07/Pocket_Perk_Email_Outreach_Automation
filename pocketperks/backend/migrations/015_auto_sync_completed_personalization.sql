-- Queue automatic category runs for a one-shot Instantly draft/lead sync after
-- personalization reports completion. The sync service still validates that
-- every lead has all sequence steps before it writes anything.
create or replace function public.enqueue_instantly_sync_for_run()
returns trigger language plpgsql security definer set search_path = pg_catalog, public as $$
begin
  if new.status = 'completed'
     and (tg_op = 'INSERT' or old.status is distinct from new.status) then
    insert into public.background_jobs(queue_name, payload)
    values ('instantly_sync', jsonb_build_object('run_id', new.id));
  end if;
  return new;
end;
$$;

revoke all on function public.enqueue_instantly_sync_for_run() from public;
