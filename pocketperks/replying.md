# Replying to Sir - five-email, UK-time update

Send a status update after the remaining deployment checks. Do not say all tests pass: the full backend suite still has pre-existing and environment-dependent failures.

> Sir, the automatic PocketPerks sequence is now set to five emails for new leads. New campaign schedules use UK time (Europe/London, including GMT/BST changes). I have kept earlier seven-email runs and their records intact. The five-email personalisation flow is ready for a controlled test; I will share generated examples for your copy review before any live launch.

Deployment checklist: apply backend migration `029_five_step_uk_template.sql` before restarting the backend. Restarting installs the new five-step automatic template. Verify the new template, one generated lead's five emails, and the Instantly draft schedule before enabling a live campaign. Historical seven-step runs retain their old template and schedule.

> Sir, I’ve updated the five-email template to follow your sequence for all business categories: a researched business signal, a hypothetical reward idea, the QR-to-wallet flow, a low-risk trial, and a polite close. Claude uses each lead’s research evidence and business type; pub-specific details are not reused. The five-step workflow now follows your suggested days 1, 4, 8, 14 and 21. I’ll share fresh examples for your review before any live launch.
