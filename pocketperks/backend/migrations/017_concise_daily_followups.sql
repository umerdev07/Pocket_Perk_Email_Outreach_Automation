-- Keep emails 3–6 as short, low-pressure nudges after the main day-three
-- follow-up. Do not introduce a new feature or repeat the full product pitch.
update public.campaign_steps s
   set context = case s.step_number
     when 3 then 'Send a short follow-up about PocketPerks and ask whether a 12-minute demo would be useful. Add no new product details.'
     when 4 then 'Send a brief, polite check-in. Do not add product details or repeat the full pitch; leave room for the reader to reply when convenient.'
     when 5 then 'Send a concise follow-up asking whether the reader would like more information before deciding about a demo. Add no new product claims.'
     when 6 then 'Send a short, low-pressure follow-up asking whether another time would be better to reconnect. Do not repeat the product pitch.'
   end
  from public.campaigns c
 where c.id = s.campaign_id
   and c.template_category is not null
   and s.step_number between 3 and 6;

update public.generic_drafts d
   set subject = case s.step_number
       when 3 then 'Would a short demo be useful?'
       when 4 then 'A quick check-in'
       when 5 then 'Would more information help?'
       when 6 then 'Should I check back another time?'
     end,
       body = case s.step_number
       when 3 then E'Hi there,\n\nJust following up on my note about PocketPerks. If a 12-minute demo would be useful, let me know. No pressure if the timing is not right.'
       when 4 then E'Hi there,\n\nI know you are busy, so I will keep this brief. No rush to reply; I am happy to follow up at a better time if that suits you.'
       when 5 then E'Hi there,\n\nJust checking whether you would like any more information before deciding if a demo makes sense. I am happy to keep it brief.'
       when 6 then E'Hi there,\n\nWould another time be better for me to get back in touch? If not, no need to reply; I will leave it there.'
     end,
       generation_status = 'succeeded',
       generation_finished_at = now()
  from public.campaign_steps s
  join public.campaigns c on c.id = s.campaign_id
 where d.step_id = s.id
   and c.template_category is not null
   and s.step_number between 3 and 6;
