"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "../../lib/auth";

type Progress = {
  batch: null | {
    id: string; file_name: string; imported_count: number; created_at: string;
    run_count: number; assigned_leads: number; processed_leads: number; failed_leads: number;
    running: boolean | null; failed: boolean | null; draft_only: boolean | null;
    email_target: number; emails_generated: number;
    sync_target: number; sync: { total: number; synced: number; duplicate_skipped?: number; pending: number; attention: number; campaign_count: number; active_campaigns: number; scheduled_campaigns: number };
  };
};

function percent(value: number, target: number) {
  return target > 0 ? Math.min(100, Math.round(value / target * 100)) : 0;
}

export default function DeliveryTracker({ apiBase = "" }: { apiBase?: string }) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [loadError, setLoadError] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const response = await apiFetch(`${apiBase}/api/delivery-progress`);
        if (!response.ok) throw new Error("Could not load progress");
        const data = await response.json() as Progress;
        if (!active) return;
        setProgress(data);
        setLoadError(false);
        const batch = data.batch;
        const working = !!batch && (!!batch.running || batch.emails_generated < batch.email_target ||
          (batch.sync_target > 0 && batch.sync.synced + (batch.sync.duplicate_skipped || 0) + batch.sync.attention < batch.sync_target));
        timer = setTimeout(poll, working ? 4000 : 30000);
      } catch {
        if (!active) return;
        setLoadError(true);
        timer = setTimeout(poll, 15000);
      }
    };
    const refreshNow = () => { void poll(); };
    window.addEventListener("pocketperks:delivery-progress-refresh", refreshNow);
    void poll();
    return () => { active = false; clearTimeout(timer); window.removeEventListener("pocketperks:delivery-progress-refresh", refreshNow); };
  }, [apiBase]);

  const batch = progress?.batch;
  if (!batch && !loadError) return null;
  const imported = batch?.imported_count || 0;
  const assigned = Math.min(batch?.assigned_leads || 0, imported);
  const campaignPct = percent(assigned, imported);
  const emailPct = percent(batch?.emails_generated || 0, batch?.email_target || 0);
  const syncResolved = (batch?.sync.synced || 0) + (batch?.sync.duplicate_skipped || 0);
  const syncPct = batch && batch.sync_target > 0 ? percent(syncResolved, batch.sync_target) : 0;
  const activationPct = batch ? percent(batch.sync.active_campaigns, batch.sync.campaign_count) : 0;
  const overall = batch ? Math.round((100 + campaignPct + emailPct + syncPct + activationPct) / 5) : 0;
  const campaignDone = imported > 0 && assigned === imported;
  const emailDone = (batch?.email_target || 0) > 0 && (batch?.emails_generated || 0) >= (batch?.email_target || 0);
  const syncDone = (batch?.sync_target || 0) > 0 && syncResolved >= (batch?.sync_target || 0);
  const activationDone = (batch?.sync.campaign_count || 0) > 0 && (batch?.sync.active_campaigns || 0) >= (batch?.sync.campaign_count || 0);
  const attention = (batch?.failed_leads || 0) > 0 || (batch?.sync.attention || 0) > 0 || !!batch?.failed;
  const headline = loadError ? "Delivery progress is temporarily unavailable" : attention ? "Some leads need attention" :
    batch?.running ? "Preparing personalized emails" : activationDone ? "Instantly campaign is active" :
    syncDone ? "Leads synced to Instantly · campaign inactive" :
    emailDone && batch?.draft_only && !batch.sync.campaign_count ? "Emails ready · Instantly sync not started" : emailDone ? "Email drafts ready · Instantly sync pending" :
    "Lead processing is in progress";

  const stages = [
    { name: "Imported", detail: batch ? `${imported} leads` : "Loading", state: "done" },
    { name: "Campaign matched", detail: batch ? `${assigned}/${imported}` : "—", state: campaignDone ? "done" : assigned ? "current" : "pending" },
    { name: "Personalization", detail: batch ? `${batch.emails_generated}/${batch.email_target} emails` : "—", state: emailDone ? "done" : batch?.running || campaignDone ? "current" : "pending" },
    { name: "Instantly sync", detail: batch ? batch.sync_target ? `${batch.sync.synced}/${batch.sync_target} added${batch.sync.duplicate_skipped ? ` · ${batch.sync.duplicate_skipped} duplicate skipped` : ""}` : batch.draft_only ? "Not started" : "Waiting" : "—", state: syncDone ? "done" : batch?.sync.pending ? "current" : "pending" },
    { name: "Campaign activation", detail: batch ? batch.sync.campaign_count ? `${batch.sync.active_campaigns}/${batch.sync.campaign_count} active${batch.sync.scheduled_campaigns ? ` · ${batch.sync.scheduled_campaigns} scheduled` : ""}` : "Not active" : "—", state: activationDone ? "done" : batch?.sync.scheduled_campaigns ? "current" : "pending" },
  ];

  return <section className="delivery-tracker" aria-label="Lead delivery progress" aria-live="polite">
    <div className="delivery-tracker-top">
      <div className="delivery-tracker-title"><span className="delivery-tracker-icon" aria-hidden="true">↗</span><div><b>{headline}</b><small>{batch ? `${batch.file_name} · Latest import · ${overall}% overall` : "Checking the latest import status"}</small></div></div>
      <span className={`delivery-tracker-percent ${attention ? "attention" : ""}`}>{batch ? `${overall}%` : "…"}</span>
    </div>
    <div className="delivery-progress-track" role="progressbar" aria-label="Overall delivery progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={overall}><span style={{ width: `${overall}%` }} /></div>
    <ol className="delivery-stages">{stages.map((stage, index) => <li key={stage.name} className={`delivery-stage ${stage.state}`}><span className="delivery-stage-node">{stage.state === "done" ? "✓" : index + 1}</span><span className="delivery-stage-copy"><b>{stage.name}</b><small>{stage.detail}</small></span></li>)}</ol>
    {batch && batch.email_target > 0 && <div className="delivery-tracker-foot">{batch.failed_leads ? `${batch.failed_leads} lead(s) had personalization errors.` : batch.running ? `${batch.processed_leads} of ${batch.assigned_leads} leads processed; email drafts are updating automatically.` : emailDone ? "All expected email drafts are generated. This tracker does not mean any email was sent." : "Email count is based on saved personalized drafts."}</div>}
  </section>;
}
