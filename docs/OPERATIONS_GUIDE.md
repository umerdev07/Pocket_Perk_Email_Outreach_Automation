# PocketPerks Operations Guide

**Internal operating guide | Review draft | 18 November 2026**

This guide explains how an invited PocketPerks team member can use the workspace from sign-in through lead import, email review, campaign sending, reply handling, and day-to-day checks. It is written for people using the website, not for software developers.

> **Important:** PocketPerks records work and coordinates with Instantly. Instantly controls the actual send time. A message marked as sent means the sending provider confirmed it; it does not prove inbox placement or that a person read it. Start with a small, approved batch and increase volume only after the results are checked.

## Quick route through the workspace

1. Sign in with an invitation and your own password.
2. Import a clean CSV or Excel lead file and review every result category.
3. Create or choose an approved campaign with clear, relevant instructions.
4. Prepare personalized emails and resolve anything waiting in Human Approval.
5. Start one run with the correct lead batch and active sending inboxes.
6. Watch the run and provider status. Pause if something looks wrong.
7. Read replies, answer in the existing thread when appropriate, and record opt-outs.

```mermaid
flowchart LR
    A[1. Sign in] --> B[2. Import and review leads]
    B --> C[3. Set up campaign]
    C --> D[4. Prepare personalized drafts]
    D --> E[5. Choose batch and active inboxes]
    E --> F[6. Instantly follows schedule and limits]
    F --> G[7. Check confirmed sends and replies]
    G --> H[8. Reply or record opt-out]
```

Drafts flagged by content checks stop in Human Approval for a person to review. Other eligible drafts can move ahead.

## Page-by-page walkthrough

Use the left navigation to move between work areas. The pages serve different purposes; completing a step on one page does not always mean the next step has happened. For example, an approved draft is not yet a sent email, and an uploaded file is not automatically a running campaign.

Use the **Night mode / Day mode** control to switch the workspace between dark and light appearance. Your choice is remembered in this browser.

### Landing page and sign-in

The landing page describes PocketPerks and links to sign in. Workspace access is invitation-only. Open the sign-in page, enter the invited email address and password, and select **Sign in**. Use the eye control beside the password field if you need to check what you typed. If you do not yet have access, ask the workspace admin for an invitation rather than creating a separate account.

If the password is forgotten, enter the account email, select **Forgot password? Send a reset link**, and open the reset message sent to that address. Follow its link, choose and save a new password, then return to sign in. If the email does not arrive, check spam and ask the admin to check account-email delivery. Never send a password or reset link to the admin.

### Dashboard

After sign-in, the Dashboard gives a quick view of the shared workspace. The summary cards show items such as leads, replies, messages waiting for provider confirmation, active sending campaigns, and shared configured sending capacity. Read the small explanation under each number: a workspace total is different from the numbers for one selected run.

The **Latest campaign activity** area shows the selected campaign run, its processed leads, waiting messages, confirmed sends, and items needing review. The charts and task-status panel help spot changes over time. Select the campaign/run you want to inspect, then compare matching counts and time ranges. **Confirmed sent** means Instantly reported a send; it is not proof of inbox placement or reading.

The shared capacity card is based on configured active inbox limits and PocketPerks reservations. It is not a live count of Instantly sends already used today and is not an exact date-by-date forecast. A run labelled **Waiting for capacity** is waiting in PocketPerks' campaign-run queue; see the capacity section below.

### Import Leads

Use this page to upload a CSV or Excel file. Choose the file, wait for its preview, then review the imported and not-imported tabs and the totals. Open the saved batch to inspect imported rows and campaign-ready email drafts. Only rows marked imported belong to that batch; duplicates, invalid rows, rejected rows, and opted-out addresses need the handling described in the import section.

### Campaigns

Use **Campaigns** to create a campaign draft, edit an eligible campaign, and see its schedule and daily cap. Give each campaign a clear name. Enter the sequence length, campaign cap, start/end time, allowed days and hours, campaign instructions, and a distinct context for each email step. Review the saved details before using **Start Campaign** from the batch or run flow.

Where shown, use **Pause** to stop further provider sending while you investigate; confirm the paused state in Instantly. Editing message content can reset approvals and regenerate drafts. A started campaign may be locked; create a new campaign when the app says it cannot be edited. Deleting a batch or a draft is not a substitute for pausing an active provider campaign.

### Human Approval

This page contains emails that need a person to review them. Open each item, read the complete subject and body, compare it with the lead's business facts and campaign instructions, then choose **Approve** only if it is accurate and suitable. If something is wrong, edit it if permitted or reject it with a clear reason. An edit is checked again. Approval allows an email to continue; it does not mean the email has been sent.

### Lead Replies

Use this page to read and manage replies synced from Instantly. Open the conversation, check which lead and campaign it belongs to, and read the full thread before acting. Admins and operators can send a reply in the existing conversation and record an opt-out. Reviewers can read conversations but cannot send replies or manage opt-outs. Only an admin can delete reply records or manage the suppression list.

If a person asks not to receive more messages, an admin or operator should select **Opt out**. This records the request and blocks future outreach to that address. Deleting the reply is not the same as opting out. The separate suppression tools are for authorized admins to review or correct suppression records; release an address only after checking the request and permission.

### Account settings

All team members can view their own account details. Admins use **Team access** to invite employees, change roles, pause access, restore access, or permanently delete an account. The workspace data is shared company data; adding a user does not create a separate set of campaigns or leads.

To invite someone, enter their email, choose **Operator**, **Reviewer**, or **Admin**, and send the invitation. The invitee receives an email link and chooses their own password; the admin should never send a shared password. The invitation link expires after 48 hours. To change a role, request the new role and have that team member confirm the email link; their current role remains until confirmation. Login-email changes require confirmation from both the current and new email addresses. Password resets are completed by the account holder through the email link. Pausing or removing access preserves the account history; permanent deletion cannot be undone. Keep at least one active admin.

## 1. What the workspace is for

PocketPerks is a shared company workspace for preparing business outreach. Team members use the same lead, campaign, draft, review, reply, and activity records. A new login does **not** create a private copy of the company data.

The website is the place to prepare and monitor work. The main services behind it are:

- **PostgreSQL:** stores the workspace's users, lead records, campaigns, drafts, replies, and job progress.
- **Instantly:** sends outreach from the selected sending inboxes and provides sending and reply information.
- **Claude:** helps prepare draft wording from the campaign instructions and lead details.
- **Resend:** sends account emails such as invitations, password resets, and confirmation links.

These services have different jobs. An Instantly outreach issue is not fixed by changing Resend, and account confirmation mail is not sent through the outreach campaign.

## 2. Team access and account emails

### Roles in plain language

| Role | What it is for |
| --- | --- |
| Admin | Looks after workspace access and the overall operation. Keep at least one active admin. |
| Operator | Prepares leads and campaigns and follows the operating process. |
| Reviewer | Checks messages that need a person and works with lead replies. The workspace shows only the pages and actions allowed for that account. |

All roles work with the same company's records. If an action is missing or access looks broader or narrower than expected, stop and ask an admin to check the role before sharing or changing data.

### Send a team invitation (admin)

1. Open **Account settings** and go to **Team access**.
2. Enter the employee's email and choose the role they need. Give only the access required for their work.
3. Select **Send invitation**. The employee receives an invitation/confirmation email from the account-email service.
4. The employee opens the link and creates their own password. If the invitation email is missing, check the address and spam folder, then ask the admin to check Resend status.

### Accept a team invitation

1. Open the invitation sent to the invited work email.
2. If the link is valid, choose a password of at least 12 characters and finish acceptance.
3. Sign in with that email and the password you chose. The admin should not send you another person's password.
4. If the page says the invitation is invalid or expired, do not reuse an old link. Ask the admin to cancel or refresh the invitation and send a new one. Invitations expire after 48 hours.
5. If the invitation email does not arrive, check the exact address and spam folder. Ask an admin to check account-email delivery; do not paste mail credentials into a message.

### Password reset, login email change, and role change

- **Forgot password:** on sign-in, enter your account email and choose **Forgot password? Send a reset link**. Open the message sent to that same account, follow the reset link, enter and save the new password, then sign in again. The password changes only after it is saved through the link. If no email arrives, check spam and ask an admin to check Resend delivery; do not ask for another person's password.
- **Change login email:** start this while signed in. Confirmation is required at both the current and new addresses. The address does not change until both links are confirmed. Keep the existing account session until the page says the change is complete; then sign in with the new address and the same password.
- **Change a team role:** the requested role remains pending until the team member confirms the link sent by email. Their current role remains in place before confirmation.
- **Pause or remove access:** this prevents sign-in and preserves shared company history. An admin can restore access later. Permanent account deletion cannot be undone; shared campaign and lead records are kept.

### Access and session problems

If the page says your session expired, sign in again. A browser tab left open for a long time may need a refresh after signing in. Do not repeatedly submit a password if it is not accepted; confirm the email spelling, reset the password through the email link, and ask the admin to verify that the account is active.

## 3. Import and review a lead file

### Prepare the file

Use CSV or XLSX. The current import accepts up to 10,000 data rows and a file up to 15 MB. Use one header row and the required column names below. `First name` is optional.

| Required column | What to put there |
| --- | --- |
| Business name | The business's public name |
| Business category | The correct type, such as Cafe or Barber Shop |
| Business email | The address you intend to contact |
| Phone number | Public business number, if known |
| Website URL | The business website or public profile |
| City | Business city or town |
| Full address | Public business address |
| Email source URL | Where the email address was found |
| Email verification result | The result from the email checking tool |
| Verification tool | Tool and check details, if available |
| Quality flags | Relevant concern, or leave blank |
| First name (optional) | A real contact first name, when verified |

Keep email addresses and business names in separate columns. Use a real business category: the campaign's wording uses this category. Do not label a cafe as a barber shop just to get a different email style.

### Upload and read the result

1. Open **Import Leads** and choose the CSV or Excel file.
2. Wait for the preview. If it says **Unexpected server error**, stop retrying the same file repeatedly. Check the file format and size, then ask an admin to check the website health and recent backend logs.
3. Review the totals and the **Imported** and **Not imported** tabs before proceeding.
4. Use only the imported rows that you intended to contact. Read the result and reason for each row marked duplicate, invalid, rejected, or opted out.
5. If a row is wrong, correct the source file and upload it as a new batch. Do not try to force a suppressed address through.

### What the import results mean

- **Imported:** accepted into this batch and may be eligible for a campaign.
- **Duplicate:** the email address or recognized business website domain is already present in the workspace or earlier in the same file. The duplicate check does not decide that two businesses are the same based only on their names or categories. Social-network profile hosts such as Facebook are not treated as a unique business domain.
- **Invalid:** the business email is missing or does not look like a valid email address.
- **Rejected:** a required business detail is missing or the row cannot be accepted.
- **Opted out / suppressed:** this email address previously asked not to receive outreach. Keep it out of future campaigns.

**If a different business is marked duplicate:** compare the email and business website/domain with the already imported lead. Correct a mistaken source value only if the source confirms it. Do not delete an active lead batch just to make the duplicate count disappear. If the two rows have different valid emails and distinct business websites but still collide, save the batch name and row number and ask an admin to investigate the duplicate rule.

## 4. Set up a campaign

Open **Campaigns** and choose **New Campaign**. Fill these in before creating the draft campaign:

1. **Campaign name:** make it easy to tell the audience and purpose apart.
2. **Total number of emails:** choose the actual sequence length, from 1 to 10.
3. **Daily campaign email limit:** the most this campaign may use in a day, including follow-ups. The selected Instantly inboxes have their own limits too.
4. **Campaign start and end:** the overall allowed dates and times. Use the displayed timezone, normally Asia/Karachi for this workspace.
5. **Daily sending hours and days:** the permitted sending window. A follow-up that becomes due outside these times or on an unselected day waits for an eligible window.
6. **Campaign Description / Instructions:** state the audience, relevant PocketPerks point, and the goal of the message.
7. **Email context:** give each email one clear task. Email 1 introduces; Email 2 follows up; later emails can be timed follow-ups, a close-the-loop message, or a manual note after a confirmed conversation, depending on the selected trigger.

Use specific, readable instructions. For example: "Introduce the phone-based loyalty card to cafe owners. Explain that the core card has no monthly subscription and invite them to a short demo." Random text or unrelated instructions may create irrelevant copy; if the form warns that context is unclear, rewrite it before continuing.

For the standard automatic sequence, each follow-up is set to wait **3 days** after the previous email. This is a wait, not an exact clock time. The send-day and sending-hour rules still apply. A later eligible day may move the actual send later.

### Edit rules

Before the campaign has a run, schedule-only edits keep the approved email drafts. Changing email content or its context can reset approval and regenerate drafts. Once a campaign has been started, the app locks it against edits. Create a new campaign when the message or sequence must change after a run has begun; do not assume that changing the campaign changes a provider campaign already created.

## 5. Prepare drafts and handle Human Approval

Starting a run prepares personalized messages for eligible leads. This stage may take time; the progress page should show processed leads and draft counts. Closing the browser does not cancel the background preparation.

To review a message, open **Human Approval**, choose an item, and check the recipient, business, subject, body, and opt-out wording. Approve only a correct, relevant message; reject or edit anything that is inaccurate, mismatched to the business category, or makes unsupported claims. If the app sends an edited message back for review, read it again before approving. Track the item until its status changes; approval alone is not a send confirmation.

- Low-risk emails can move directly to the sending queue. An empty **Human Approval** page does not mean no emails were prepared.
- Medium- and high-risk emails wait in **Human Approval**. Read the full subject and body, check the lead facts and category, and correct unsupported claims or awkward wording.
- Approving means the message is allowed to continue. It does **not** mean it has been sent.
- If a reviewer edits a message, the checks run again. A message can remain in review until the issue is fixed.
- Reject a message that is wrong or unsuitable. Do not approve a message just to clear the queue.
- A manual "after conversation" email should only be sent after the conversation or visit actually happened. It is not a timed follow-up.

## 6. Start a campaign safely

Before selecting **Start Campaign**, check the following:

- The lead batch is the right one and the imported lead count is expected.
- The campaign is approved and its dates, timezone, sending days, hours, and daily cap are right.
- The selected sending inboxes are active and available. Do not select an inbox that is not shown as available.
- The estimated pace and remaining shared capacity are acceptable.
- Any required Human Approval items are resolved.
- The send mode and launch behavior have been confirmed by an admin for the environment. A test setup does not send real outreach. Do not change live settings yourself.

Then start the run once. PocketPerks prevents starting the same campaign with the same lead batch again. If it says the pair has already been started, open the existing run and check its status. Do not delete provider records or repeat Start to clear the message.

### What happens next

1. PocketPerks creates the run and prepares eligible lead emails in the background.
2. Messages needing review wait in Human Approval.
3. PocketPerks checks shared capacity before syncing the run to Instantly. If full, it marks the run **Waiting for capacity** and queues it for automatic retry.
4. Queueing holds the campaign run, not individual email slots. A next-day send is not guaranteed; after admission, Instantly applies the campaign schedule and inbox limits, and sends may wait for a later eligible window.
5. Depending on launch settings and campaign dates, Instantly may show the campaign as a draft, scheduled, or active.
6. Check the provider status and PocketPerks run status before assuming sending began.
7. Provider-confirmed sends and replies sync back into PocketPerks. Synchronization can take time.

A browser closing or a laptop shutting down should not stop an already-created VPS run, because the background work runs on the server. However, the provider campaign still needs to be successfully synced and active or scheduled. Confirm the status in both places rather than relying on the browser window.

### Campaign overlap and shared daily capacity

A two-email sequence does **not** send 200 messages per day from one 100-lead batch. It can send up to 200 messages across the full sequence: 100 first emails, then up to 100 follow-ups about three days later. Daily totals rise when messages from different campaigns or lead batches are due on the same date.

| Example | Total for one 100-lead batch | Typical sending pattern |
| --- | ---: | --- |
| 1 timed email | Up to 100 | 100 on the first eligible sending date |
| 2 timed emails | Up to 200 | 100 first emails, then 100 follow-ups about 3 days later |
| 3 timed emails | Up to 300 | 100 per step, with each follow-up about 3 days after the previous one |

Example, with 100 leads per campaign and all dates allowed for sending:

| Day | Messages due | Day total |
| --- | --- | ---: |
| Day 1 | Campaign A, Email 1: 100 | 100 |
| Day 2 | Campaign B, Email 1: 100 | 100 |
| Day 3 | No messages due | 0 |
| Day 4 | Campaign A, Email 2 follow-up: 100 + Campaign C, Email 1: 100 | 200 |

Daily total = all first emails due that day + all follow-ups due from every campaign that day. If a date is outside the campaign's allowed sending days or hours, Instantly moves eligible messages to a later window, which can change the overlap date. Each campaign's daily cap includes its follow-ups; all campaigns share the selected inbox limits.

**How the PocketPerks capacity queue works:** when you start a run, PocketPerks compares its requested reservation with other overlapping reservations and the configured shared limit. If there is not enough capacity, it records the run as **queued / Waiting for capacity** and the background worker checks again automatically. When the reservation can be admitted, PocketPerks continues the run and syncs it to Instantly. This is a queue for whole campaign runs, not a date-by-date queue that assigns each email a guaranteed slot. It may move forward the next day if capacity is then available, but the date is not guaranteed; campaign dates, selected sending days/hours, other reservations, and Instantly's per-inbox limits still apply. Check the run status in PocketPerks and the campaign status in Instantly.

The last reported provider snapshot was 210 configured emails/day across five active inboxes. At that snapshot, 200/day for a rolling two-step program would leave only 10/day before warm-up, other campaigns, or other provider usage. A rolling three-step program at 100 new leads/day can need about 300/day once all steps are due; 210/day would not cover that plan. Check Instantly's current usage because the snapshot may have changed.

**What PocketPerks currently calculates:** it reads configured daily limits for active inboxes and reserves a run-level amount based on campaign cap and lead/step count. It compares campaign date windows, not each calendar day's exact first-touch and follow-up schedule. The screen shows configured maximum and PocketPerks reservations; it does not include Instantly's actual sends today (`live_daily_usage_available` is false). Treat it as a planning guard, not an exact daily forecast. Other campaigns and warm-up can leave less capacity than shown.

A small live workflow with two leads has been reported. Sustained 100-new-lead/day sending has not been verified. Start small; do not describe 100/day as proven until a staged load check confirms overlaps and actual Instantly usage.
## 7. Monitor, pause, and resume

Use the Dashboard and run details. **Preparing** means drafts are in progress; **Waiting to send** means no send confirmation yet; **Confirmed sent** means Instantly reported a send, not inbox placement or a read. **Needs review** and **Not added** need attention. **Active** means the provider campaign is on, not that every lead received every step.

If the wrong message or inbox is being used, choose **Pause** and confirm Instantly shows it paused. Pause cannot recall messages already sent. Resume only after checking the cause, schedule, and caps. If provider confirmation is missing, assume it may still be running and ask the admin.

## 8. Read and handle replies

1. Open **Lead Replies**, refresh if needed, and confirm the sender, lead, campaign, and full conversation.
2. Admins and operators can send a checked response in the existing thread. Reviewers can read the reply but must pass it to an admin or operator to answer.
3. If the person asks to stop, an admin or operator selects **Opt out**. This blocks future outreach. Reviewers should flag the request; they cannot opt out the address themselves.
4. Deleting a reply does not stop outreach or remove an opt-out. Only an admin may delete a reply or review/release a suppression, and only after checking the record. A manual conversation email is for after the conversation or visit actually happened.

## 9. Daily operating checklist

Before a run, check the batch results and sample the leads. Verify the audience, approved message, inboxes, schedule, sequence, daily cap, shared capacity, and overlapping runs; resolve review items and opt-out requests. Start small after changing copy or sending settings.

While running, monitor progress, capacity-queue status, Instantly status, confirmed sends, failures, and replies. If the audience, message, sender, or count is wrong, pause and confirm it in Instantly. At day end, record the campaign/run, batch, sends, replies, opt-outs, failures, and anything queued. Never record passwords, reset links, tokens, or API keys.

## 10. Common problems and the safe next step

| What you see | What it usually means | Safe next step |
| --- | --- | --- |
| Sign-in says email/password do not match | Wrong address/password, inactive account, or reset not completed | Check spelling and account status; use Forgot password and finish the emailed link. Ask an admin if it still fails. |
| Session expired in Account Settings | The sign-in session ended | Sign in again, reopen Account Settings, and retry once. |
| Invitation says invalid or expired | Link expired, was already used, or does not match the invitation | Ask the admin for a fresh invitation to the intended email. |
| Import preview returns an error | File format/header/content issue or backend problem | Use CSV/XLSX with the required headers and under the file limits. If still failing, capture the filename and time and ask an admin to check service health/logs. |
| Deleting a batch does not stop campaign sending | A batch deletion is not a provider campaign pause | Do not delete it to cancel sending. First ask an admin to confirm its run and Instantly campaign are complete, absent, or paused. Keep the source file until then. |
| A lead appears as duplicate | Email or business website domain matches another row | Check both records and the source data. Shared social profile domains are not unique business domains. Ask an admin if distinct verified data still collides. |
| A draft is visible but the campaign is not active | The run may be waiting for review, sync, senders, a start time, capacity, or launch configuration | Check PocketPerks run status and Instantly campaign status. Do not create a second run. Ask an admin if the reason is unclear. |
| Run is waiting for capacity | Its requested run reservation is not currently available | The worker checks again automatically. Review the shared limit and overlapping runs; once admitted, confirm it appears in Instantly. Next-day admission depends on capacity and schedule; do not raise limits just to clear the queue. |
| Campaign end date moved | The run estimate needed more scheduled time | Read the exact adjusted end date. The daily hours, selected inboxes, and provider limits still apply. Ask an admin if the new end date is unacceptable. |
| Dashboard and Instantly counts differ | Data may be syncing, or the screens count different things | Compare the same campaign, run, time range, and confirmed-send metric. Refresh after sync. Never edit database counts manually. |
| Campaign says it was already started | That batch/campaign pair already has a run | Open and use its existing run. Import a new batch only if there are genuinely new leads. |
| Pause/resume shows an error or uncertain status | PocketPerks could not confirm the provider action | Check Instantly directly. Assume it may still be running until Instantly confirms pause. |
| Reply sync is delayed | Provider data has not yet reached PocketPerks | Refresh or run reply sync once, then check the provider. Avoid creating a second reply or manual duplicate. |
| Account email does not arrive | SMTP/provider setup, sender verification, or recipient filtering may be involved | Check spam and the exact address. Ask an admin to verify Resend status and backend email logs without exposing the API key. |
| Health page reports an error | One service or its database connection may be unhealthy | Stop campaign changes. Ask the server admin to check the public health result, Compose service state, and recent logs. |

When reporting a problem, include the page, campaign name, run ID if shown, approximate time and timezone, what action you took, and the exact safe error text. Remove recipient personal data and secrets where they are not needed.

## 11. Admin-only service care

These actions are for the server admin. Operators and reviewers should not edit server settings or run deployment commands.

### Health, secrets, and backups

Open `https://pocket-perks.co.uk/api/health`; it should report the backend working and PostgreSQL connected. After a release, also check the services and confirm the migration job completed. If unhealthy, pause campaigns if needed and investigate before retrying.

Keep passwords, database URLs, SMTP/API keys, and webhook secrets out of Git, chat, and screenshots. Keep PostgreSQL private. Store encrypted backups away from the VPS and test restores only in a separate environment.

### Releases, rollback, and data

The server admin deploys committed local `main` with the existing release script; GitHub is backup/source control, not the VPS deployment source. Keep a database backup and the previous release, wait for migrations and health checks, then verify sign-in and one small workflow. If checks fail, use the admin rollback procedure; never delete live data to troubleshoot. Compose applies PostgreSQL migrations before the backend starts; verify the applied list. Old Supabase records were not copied into the fresh VPS database.
## 12. Current readiness notes

As recorded on 18 November 2026; recheck before handover: a two-lead live workflow was reported, but 100 new leads/day is not load-verified. The earlier 210/day snapshot leaves little headroom for a rolling two-step plan and does not cover three steps at 100 new leads/day. Confirm a reset/invitation email after the VPS SMTP change, public health, and applied migration list.
## Plain-language terms

A **batch** is one saved lead-file upload. A **campaign** is the email sequence and its schedule. A **run** is that campaign started with one batch. **Confirmed sent** means Instantly confirmed a send; it does not prove inbox placement. A **suppressed** address is blocked from future outreach after an opt-out.

