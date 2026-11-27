-- Allow automatically created templates for categories beyond cafe/pub/salon.
do $$
declare check_row record;
begin
  for check_row in
    select conname from pg_constraint
     where conrelid='public.campaigns'::regclass and contype='c'
       and pg_get_constraintdef(oid) ilike '%template_category%'
  loop
    execute format('alter table public.campaigns drop constraint %I', check_row.conname);
  end loop;
end;
$$;

alter table public.campaign_runs
  add column if not exists template_category text;

