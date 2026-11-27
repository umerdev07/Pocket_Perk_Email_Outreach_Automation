-- Keep the final follow-up instruction easy for the copy validator to verify.
update public.campaign_steps s
   set context = 'For this final follow-up, thank the reader, say we will leave it here, and leave the door open for future contact. Do not ask for another meeting.'
  from public.campaigns c
 where c.id = s.campaign_id
   and c.template_category is not null
   and s.step_number = 7;
