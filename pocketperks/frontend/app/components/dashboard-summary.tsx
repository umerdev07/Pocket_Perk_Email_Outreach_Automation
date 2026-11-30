"use client";

import { apiFetch } from "../../lib/auth";
import { Area, CartesianGrid, Cell, ComposedChart, Line, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { useCallback, useEffect, useState } from "react";
import type { WorkspaceRole } from "../../lib/auth";

type RunDetail = {
  run_id: string;
  campaign_id: string;
  campaign_name: string;
  status: string;
  total_leads: number;
  processed: number;
  skipped: number;
  failed_leads: number;
  queued_emails: number;
  sent_emails: number;
  failed_emails: number;
  pending_review_emails: number;
  bounced_emails: number;
  cancelled_after_bounce: number;
  stopped_after_reply_emails: number;
  not_added_emails: number;
  instantly_added_leads?: number;
  already_in_instantly_leads?: number;
  other_skipped_leads?: number;
  instant_sync_lead_total?: number;
  instantly_leads?: Array<{ business_name: string; email: string; business_category?: string; status: string; reason?: string | null }>;
  category_breakdown?: Array<{ business_category: string; lead_count: number; email_tasks: number; waiting_emails: number; not_added_emails: number; sent_emails: number; skipped_leads: number; already_in_instantly_leads: number }>;
  sync_status: string;
  sync_error?: string | null;
  created_at: string;
  finished_at?: string | null;
};

type Summary = {
  total_leads: number;
  total_campaigns: number;
  approved_campaigns: number;
  pending_approvals: number;
  queued_not_sent: number;
  not_added_emails: number;
  active_runs: number;
  total_replies: number;
  unread_replies: number;
  instantly_campaigns: number;
  instantly_leads_synced: number;
  instantly_active_campaigns: number;
  instantly_completed_campaigns: number;
  instantly_auto_launch_enabled: boolean;
  daily_email_capacity: number;
  provider_daily_email_capacity?: number;
  daily_email_capacity_is_configured_maximum?: boolean;
  effective_daily_email_capacity?: number | null;
  ramp_status_available?: boolean;
  ramp_enabled_inbox_count?: number;
  capacity_sync_available?: boolean;
  eligible_inbox_count?: number;
  capacity_source?: string;
  reserved_daily_emails: number;
  remaining_daily_emails: number;
  waiting_capacity_leads?: number;
  queued_capacity_runs: number;
  upcoming_estimated_daily_emails: number;
  upcoming_campaign_daily_caps: number;
  upcoming_capacity_runs: {
    campaign_name: string;
    start_at: string;
    timezone: string;
    capacity_state: "reserved" | "queued";
    provider_status: string;
    estimated_daily_emails: number;
    campaign_daily_cap: number;
  }[];
  recent_completed_campaigns: { campaign_name: string; completed_at: string }[];
  latest_run: RunDetail | null;
  recent_runs: { run_id: string; campaign_name: string; status: string; sync_status: string;
    sync_error?: string | null; total_leads: number; created_at: string }[];
  activity: {
    available?: boolean;
    days: { date: string; leads: number; replies: number; sent?: number; queued?: number; not_added?: number; bounced?: number }[];
    campaign_status: { status: string; count: number }[];
    email_status: { status: string; count: number }[];
  };
  bounce_activity: {
    available: boolean;
    total: number;
    hard: number;
    soft: number;
    unknown: number;
    recent: {
      event_key: string;
      email?: string | null;
      bounce_type: "hard" | "soft" | "unknown";
      reason?: string | null;
      step_number?: number | null;
      email_account?: string | null;
      event_at: string;
      match_status: "matched" | "unmatched";
      business_name?: string | null;
      campaign_name?: string | null;
    }[];
  };
};

type Props = {
  apiBase: string;
  refreshKey: number;
  role: WorkspaceRole;
  onNavigate: (page: "Campaigns" | "Human Approval" | "Lead Replies") => void;
};

const ROLE_GUIDANCE: Record<WorkspaceRole, { title: string; description: string }> = {
  admin: { title: "Admin · Workspace owner", description: "Manage team members and roles, oversee workspace data, and use all outreach and review tools." },
  operator: { title: "Operator · Outreach work", description: "Import leads, prepare and manage campaigns, and handle workspace replies. Team roles are managed by an admin." },
  reviewer: { title: "Reviewer · Email review", description: "Review flagged drafts, approve or reject messages, and read lead replies. Admins and operators send replies and manage opt-outs; only admins delete replies." },
};

export default function DashboardSummary({ apiBase, refreshKey, role, onNavigate }: Props) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activityDays, setActivityDays] = useState(14);
  const [activeActivitySeries, setActiveActivitySeries] = useState<string[]>(["leads", "replies", "sent", "queued", "not_added", "bounced"]);
  const [selectedEmailStatus, setSelectedEmailStatus] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [selectedRunCategory, setSelectedRunCategory] = useState("");
  const [selectedRunDetail, setSelectedRunDetail] = useState<RunDetail | null>(null);
  const [runDetailLoading, setRunDetailLoading] = useState(false);
  const [runDetailError, setRunDetailError] = useState("");
  const [runControlBusy, setRunControlBusy] = useState(false);
  const [runControlError, setRunControlError] = useState("");

  const loadSummary = useCallback(async (showBusy = true) => {
    if (showBusy) setLoading(true);
    setError("");
    try {
      const response = await apiFetch(`${apiBase}/api/dashboard/summary?days=${activityDays}`);
      const data = await response.json() as Summary & { detail?: string };
      if (!response.ok) throw new Error(data.detail || "Could not load dashboard totals.");
      setSummary(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load dashboard totals.");
    } finally {
      if (showBusy) setLoading(false);
    }
  }, [apiBase, activityDays]);

  useEffect(() => {
    void loadSummary();
    const refresh = () => { if (document.visibilityState !== "hidden") void loadSummary(false); };
    const timer = window.setInterval(refresh, 15_000);
    window.addEventListener("focus", refresh);
    window.addEventListener("pocketperks:workspace-data-refresh", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pocketperks:workspace-data-refresh", refresh);
    };
  }, [loadSummary, refreshKey]);

  useEffect(() => {
    const runs = summary?.recent_runs || [];
    if (!runs.length) {
      setSelectedRunId("");
      setSelectedRunDetail(null);
      return;
    }
    if (!selectedRunId || !runs.some(run => run.run_id === selectedRunId)) {
      setSelectedRunId(runs[0].run_id);
    }
  }, [summary, selectedRunId]);

  useEffect(() => {
    if (!selectedRunId || !summary) return;
    if (summary.latest_run?.run_id === selectedRunId) {
      setSelectedRunDetail(summary.latest_run);
      setRunDetailError("");
      return;
    }
    let cancelled = false;
    setRunDetailLoading(true);
    setRunDetailError("");
    void apiFetch(`${apiBase}/api/dashboard/runs/${selectedRunId}`).then(async response => {
      const data = await response.json() as RunDetail & { detail?: string };
      if (!response.ok) throw new Error(data.detail || "Could not load this campaign activity.");
      if (!cancelled) setSelectedRunDetail(data);
    }).catch(cause => {
      if (!cancelled) setRunDetailError(cause instanceof Error ? cause.message : "Could not load this campaign activity.");
    }).finally(() => { if (!cancelled) setRunDetailLoading(false); });
    return () => { cancelled = true; };
  }, [apiBase, selectedRunId, summary]);

  const cards = summary ? [
    { label: "Total leads", value: summary.total_leads, hint: "Imported and available", tone: "violet" },
    { label: "Campaigns", value: summary.total_campaigns, hint: `${summary.approved_campaigns} approved`, tone: "blue" },
    { label: "Needs approval", value: summary.pending_approvals, hint: "Human review required", tone: "amber" },
    { label: "Waiting to send · email tasks", value: summary.queued_not_sent, hint: "Tasks for leads synced to Instantly; not yet reported as sent", tone: "amber" },
    { label: "Email tasks not added", value: summary.not_added_emails, hint: "Prepared tasks for leads not synced to an Instantly campaign", tone: "amber" },
    { label: "Bounce events", value: summary.bounce_activity?.total || 0, hint: summary.bounce_activity?.available === false ? "Details unavailable" : `${summary.bounce_activity?.hard || 0} hard · ${summary.bounce_activity?.soft || 0} temporary · ${summary.bounce_activity?.unknown || 0} need review`, tone: "amber" },
    { label: "Emails being prepared", value: summary.active_runs, hint: "Currently processing", tone: "blue" },
    { label: "Active sending campaigns", value: summary.instantly_active_campaigns, hint: `${summary.instantly_completed_campaigns} completed · ${Math.max(0, summary.instantly_campaigns - summary.instantly_active_campaigns - summary.instantly_completed_campaigns)} other provider records may be drafts, scheduled, paused or need attention${summary.instantly_auto_launch_enabled ? " · automatic start on" : " · automatic start is off"}`, tone: "violet" },
    { label: "Configured daily sending maximum", value: summary.capacity_sync_available === false ? "Unavailable" : `${summary.daily_email_capacity}/day`, hint: summary.capacity_sync_available === false ? "Could not refresh Instantly inbox limits. Try Refresh again." : `Maximum across ${summary.eligible_inbox_count ?? "connected"} active inboxes · ${summary.reserved_daily_emails} reserved against this maximum. ${summary.ramp_status_available ? `Instantly Slow Ramp is on for ${summary.ramp_enabled_inbox_count ?? 0}/${summary.eligible_inbox_count ?? 0} inboxes` : "Instantly Slow Ramp status is unavailable"}; current ramp-adjusted capacity is not reported by Instantly.`, tone: "blue" },
    { label: "Upcoming campaign plans", value: summary.upcoming_capacity_runs.length, hint: summary.upcoming_capacity_runs.length ? `Estimated ${summary.upcoming_estimated_daily_emails}/day · campaign caps total ${summary.upcoming_campaign_daily_caps}/day` : "No future campaigns in the capacity queue", tone: "violet" },
    { label: "Leads waiting for capacity", value: summary.waiting_capacity_leads ?? 0, hint: "Verified leads waiting for a sending slot", tone: "amber" },
    { label: "Campaign runs waiting for capacity", value: summary.queued_capacity_runs, hint: "Campaigns will sync automatically as capacity opens", tone: "amber" },
    { label: "Lead entries synced to Instantly", value: summary.instantly_leads_synced, hint: "Available for scheduled campaign sending", tone: "green" },
    { label: "Lead replies", value: summary.total_replies, hint: `${summary.unread_replies} unread in PocketPerks`, tone: "amber" },
  ] : [];
  const activity = summary?.activity;
  const points = activity?.days || [];
  const chartPoints = points.map(point => ({ ...point, sent: point.sent || 0, queued: point.queued || 0, not_added: point.not_added || 0, bounced: point.bounced || 0 }));
  const activitySeries = [
    { key: "leads", label: "Leads imported", color: "#16843c" },
    { key: "replies", label: "Replies received", color: "#d92f3c" },
    { key: "sent", label: "Emails sent", color: "#4f88dc" },
    { key: "queued", label: "Email tasks waiting to send", color: "#d5a23d" },
    { key: "not_added", label: "Email tasks not added", color: "#8d6db5" },
    { key: "bounced", label: "Bounced emails", color: "#9e3541" },
  ] as const;
  const emailStatusColors: Record<string, string> = {
    generated: "#aab5ae", pending_review: "#d5a23d", approved: "#7390d4", queued: "#d5a23d", not_added: "#8d6db5",
    sent: "#16843c", sent_test: "#6eaecb", failed: "#cc5552", rejected: "#934c73",
    bounced: "#bd3d3d", cancelled: "#bd3d3d", stopped_reply: "#6d829b",
  };
  const emailStatuses = activity?.email_status?.filter(item => item.count > 0) || [];
  const emailStatusTotal = emailStatuses.reduce((total, item) => total + item.count, 0);
  const ringSegments = emailStatuses.map(item => ({ ...item, color: emailStatusColors[item.status] || "#7b8c83" }));
  const categoryBreakdown = selectedRunDetail?.category_breakdown || [];
  const visibleCategoryBreakdown = selectedRunCategory
    ? categoryBreakdown.filter(item => item.business_category === selectedRunCategory) : categoryBreakdown;
  const skippedInstantlyLeads = (selectedRunDetail?.instantly_leads || []).filter(lead =>
    (lead.status === "already_instantly" || lead.status === "skipped") &&
    (!selectedRunCategory || lead.business_category === selectedRunCategory));
  const skippedInstantlyTotal = (selectedRunDetail?.already_in_instantly_leads || 0)
    + (selectedRunDetail?.other_skipped_leads || 0);
  const visibleSkippedTotal = selectedRunCategory
    ? visibleCategoryBreakdown.reduce((total, item) => total + item.skipped_leads, 0) : skippedInstantlyTotal;
  const visibleAlreadyInInstantly = selectedRunCategory
    ? visibleCategoryBreakdown.reduce((total, item) => total + item.already_in_instantly_leads, 0)
    : selectedRunDetail?.already_in_instantly_leads || 0;
  const formatStatus = (value: string) => ({
    queued: "Waiting email tasks",
    pending_review: "Needs review",
    generated: "Draft ready",
    sent_test: "Test sent",
    failed: "Could not send",
    bounced: "Bounced",
    cancelled: "Stopped · bounced",
    stopped_reply: "Stopped · reply received",
    waiting_capacity: "Waiting for capacity", not_added: "Email tasks not added",
  }[value] || value.replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase()));
  const runStatusLabel = (run: { status: string; sync_status: string }) => {
    if (run.sync_status === "failed") return "Sync needs attention";
    if (run.sync_status === "active") return "Sending";
    if (run.sync_status === "completed") return "Sequence complete";
    if (run.sync_status === "leads_synced" || run.sync_status === "scheduled") return "Leads added · scheduled";
    if (run.sync_status === "awaiting_review") return "Waiting for review";
    if (run.sync_status === "syncing_leads" || run.sync_status === "launching") return "Adding leads";
    if (run.sync_status === "paused") return "Paused";
    if (run.sync_status === "draft_created" || run.sync_status === "pending") return "Draft · leads not added";
    if (run.status === "completed" && run.sync_status === "not_started") return "Prepared · not added";
    return formatStatus(run.status);
  };

  const controlSelectedRun = async (action: "pause" | "resume") => {
    if (!selectedRunDetail || runControlBusy) return;
    setRunControlBusy(true);
    setRunControlError("");
    try {
      const response = await apiFetch(`${apiBase}/api/campaign-runs/${selectedRunDetail.run_id}/${action}`, { method: "POST" });
      const data = await response.json() as { detail?: string };
      if (!response.ok) throw new Error(data.detail || `Could not ${action} this campaign.`);
      setSelectedRunDetail(current => current ? { ...current, sync_status: action === "pause" ? "paused" : "active" } : current);
      await loadSummary();
      if (summary?.latest_run?.run_id !== selectedRunDetail.run_id) {
        const refreshed = await apiFetch(`${apiBase}/api/dashboard/runs/${selectedRunDetail.run_id}`);
        const detail = await refreshed.json() as RunDetail & { detail?: string };
        if (refreshed.ok) setSelectedRunDetail(detail);
      }
    } catch (cause) {
      setRunControlError(cause instanceof Error ? cause.message : `Could not ${action} this campaign.`);
    } finally {
      setRunControlBusy(false);
    }
  };

  return (
    <section className="dashboard-summary" aria-labelledby="dashboard-heading">
      <div className="dashboard-heading">
        <div><small className="eyebrow">WORKSPACE OVERVIEW</small><h2 id="dashboard-heading">Dashboard</h2>
          <p>Current outreach activity at a glance.</p></div>
        <button className="secondary-button" type="button" disabled={loading} onClick={() => void loadSummary()}>
          {loading ? "Updating…" : "Refresh"}
        </button>
      </div>
      <aside className={`dashboard-role-card role-${role}`} aria-label="Your workspace role">
        <span className="dashboard-role-icon" aria-hidden="true">{role === "admin" ? "★" : role === "operator" ? "↗" : "✓"}</span>
        <div><small>YOUR WORKSPACE ROLE</small><b>{ROLE_GUIDANCE[role].title}</b><p>{ROLE_GUIDANCE[role].description}</p></div>
      </aside>
      {error && <div className="dashboard-error" role="alert"><span>{error}</span>
        <button type="button" className="link-button" onClick={() => void loadSummary()}>Try again</button></div>}
      <div className="dashboard-cards">
        {loading && !summary ? <div className="dashboard-loading">Loading dashboard totals…</div> : cards.map(card => (
          <article className={`dashboard-metric ${card.tone}`} key={card.label}>
            <small>{card.label}</small><b>{card.value.toLocaleString()}</b><span>{card.hint}</span>
          </article>
        ))}
      </div>
      {!!summary?.upcoming_capacity_runs.length && <article className="dashboard-chart-card upcoming-capacity-card">
        <div className="dashboard-chart-heading"><div>
          <h3>Upcoming campaign capacity</h3>
          <p>Today's available limit is separate from these future campaign plans.</p>
        </div></div>
        <div className="capacity-plan-list">
          {summary.upcoming_capacity_runs.map((plan, index) => {
            const planStatus = plan.capacity_state === "queued" ? "Waiting for capacity"
              : plan.provider_status === "draft_created" ? "Reserved · Instantly draft"
              : plan.provider_status === "scheduled" ? "Reserved · scheduled"
              : plan.provider_status === "active" ? "Active"
              : `Reserved · ${plan.provider_status.replace(/_/g, " ")}`;
            const startsAt = new Intl.DateTimeFormat("en-GB", {
              timeZone: plan.timezone || "Asia/Karachi", day: "numeric", month: "short",
              hour: "numeric", minute: "2-digit",
            }).format(new Date(plan.start_at));
            return <div className="capacity-plan-row" key={`${plan.campaign_name}-${plan.start_at}-${index}`}>
              <div className="capacity-plan-name"><b>{plan.campaign_name}</b><small>Starts {startsAt} · {plan.timezone}</small></div>
              <div className="capacity-plan-detail"><span className={plan.capacity_state === "queued" ? "capacity-plan-status queued" : "capacity-plan-status"}>{planStatus}</span>
                <small>Estimated {plan.estimated_daily_emails}/day · campaign cap {plan.campaign_daily_cap}/day</small></div>
            </div>;
          })}
        </div>
        <small className="latest-run-note">The cap is a maximum; the estimate reflects this run's lead batch and automatic email steps.</small>
      </article>}
      {summary?.recent_runs?.length ? <article className="dashboard-chart-card latest-run-card">
        <div className="dashboard-chart-heading"><div>
          <h3>Latest campaign activity</h3>
          <p>{selectedRunDetail ? `${selectedRunDetail.campaign_name} · ${new Date(selectedRunDetail.created_at).toLocaleString()}` : "Choose a recent campaign run to see its activity."}</p>
        </div><label className="run-history-select"><span>Recent campaigns</span><select aria-label="Select recent campaign activity" value={selectedRunId}
          onChange={event => setSelectedRunId(event.target.value)}>
          {summary.recent_runs.map(run => <option key={run.run_id} value={run.run_id}>
            {run.campaign_name} · {new Date(run.created_at).toLocaleString()} · {runStatusLabel(run)}
          </option>)}
        </select></label></div>
        {runDetailLoading ? <p className="chart-empty">Loading selected campaign activity…</p> : runDetailError ? <p role="alert" className="chart-empty">{runDetailError}</p> : selectedRunDetail && <>
          <div className="latest-run-category-filter">
            <label>Business category <select aria-label="Filter selected campaign by business category" value={selectedRunCategory}
              onChange={event => setSelectedRunCategory(event.target.value)}>
              <option value="">All categories</option>
              {categoryBreakdown.map(item => <option key={item.business_category} value={item.business_category}>{item.business_category}</option>)}
            </select></label>
          </div>
          {!!visibleCategoryBreakdown.length && <div className="latest-run-category-metrics" aria-label="Email totals by business category">
            {visibleCategoryBreakdown.map(item => <div key={item.business_category}>
              <small>{item.business_category} · {item.lead_count} leads · {item.email_tasks} emails</small>
              <b>{item.waiting_emails} waiting · {item.not_added_emails} not added · {item.sent_emails} sent</b>
            </div>)}
          </div>}
          <div className="run-history-status"><span className={`badge ${selectedRunDetail.status}`}>{selectedRunDetail.status === "completed" ? "Emails prepared" : formatStatus(selectedRunDetail.status)}</span><span className={`badge ${selectedRunDetail.sync_status === "failed" ? "failed" : selectedRunDetail.sync_status}`}>{runStatusLabel(selectedRunDetail)}</span><small>Run started {new Date(selectedRunDetail.created_at).toLocaleString()}</small>{["active", "scheduled", "launching"].includes(selectedRunDetail.sync_status) && <button type="button" className="secondary-button" disabled={runControlBusy} onClick={() => void controlSelectedRun("pause")}>{runControlBusy ? "Pausing…" : "Pause"}</button>}{selectedRunDetail.sync_status === "paused" && <button type="button" className="secondary-button" disabled={runControlBusy} onClick={() => void controlSelectedRun("resume")}>{runControlBusy ? "Resuming…" : "Resume"}</button>}</div>
          {runControlError && <p className="latest-run-warning" role="alert">{runControlError}</p>}
          {selectedRunDetail.sync_status === "failed" && selectedRunDetail.sync_error && <p className="latest-run-warning" role="status">{selectedRunDetail.sync_error}</p>}
          <div className="latest-run-metrics">
            <div><small>Leads processed</small><b>{selectedRunDetail.processed} / {selectedRunDetail.total_leads}</b></div>
            <div><small>Waiting email tasks</small><b>{selectedRunDetail.queued_emails}</b></div>
            {selectedRunDetail.not_added_emails > 0 && <div className="latest-run-warning"><small>Email tasks not added</small><b>{selectedRunDetail.not_added_emails}</b></div>}
            <div><small>Confirmed sent</small><b>{selectedRunDetail.sent_emails}</b></div>
            <div><small>Needs review</small><b>{selectedRunDetail.pending_review_emails}</b></div>
            {selectedRunDetail.bounced_emails > 0 && <div className="latest-run-warning"><small>Bounced</small><b>{selectedRunDetail.bounced_emails}</b></div>}
            {selectedRunDetail.cancelled_after_bounce > 0 && <div><small>Stopped · bounced</small><b>{selectedRunDetail.cancelled_after_bounce}</b></div>}
            {selectedRunDetail.stopped_after_reply_emails > 0 && <div><small>Stopped · reply received</small><b>{selectedRunDetail.stopped_after_reply_emails}</b></div>}
            {selectedRunDetail.failed_emails + selectedRunDetail.failed_leads > 0 &&
              <div className="latest-run-warning"><small>Failed</small><b>{selectedRunDetail.failed_emails + selectedRunDetail.failed_leads}</b></div>}
          </div>
          <section className="instant-sync-outcomes" aria-label="Skipped Instantly leads">
            <div className="instant-sync-outcomes-heading"><div><h3>Skipped lead results</h3>
              <p>{visibleAlreadyInInstantly} already in Instantly · {Math.max(0, visibleSkippedTotal - visibleAlreadyInInstantly)} other skipped</p>
            </div></div>
            {skippedInstantlyLeads.length ? <div className="instant-sync-lead-list">{skippedInstantlyLeads.map((lead, index) => {
                const label = lead.status === "already_instantly" ? "Already in Instantly · skipped" : "Skipped";
                return <div className="instant-sync-lead-row" key={`${lead.email}-${index}`}>
                  <div><b>{lead.business_name || "Unnamed lead"}</b><small>{lead.email}</small></div>
                  <div><span className={`instant-sync-lead-status ${lead.status}`}>{label}</span>
                    {lead.reason && <small>{lead.reason}</small>}</div>
                </div>;
              })}</div> : <p className="instant-sync-no-skips">No skipped leads for this campaign run.</p>}
            {visibleSkippedTotal > skippedInstantlyLeads.length &&
              <small className="latest-run-note">Showing {skippedInstantlyLeads.length} of {visibleSkippedTotal} skipped leads.</small>}
          </section>
          <small className="latest-run-note">Counts above belong to the selected run. Workspace totals are shown in the cards above.</small>
        </>}
      </article> : null}
      {summary && <div className="dashboard-charts">
        <article className="dashboard-chart-card activity-chart-card">
          <div className="dashboard-chart-heading"><div><h3>Workspace activity</h3><p>Imported leads and received replies over time</p></div>
            <label className="chart-period-select"><span>Range</span><select aria-label="Workspace activity date range" value={activityDays} onChange={event => setActivityDays(Number(event.target.value))}>
              <option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option><option value={90}>90 days</option>
            </select></label></div>
          {activity?.available === false ? <p className="chart-empty">Activity charts are temporarily unavailable.</p> : <>
            <div className="activity-chart-filters" aria-label="Choose activity metrics">
              {activitySeries.map(series => <button key={series.key} type="button"
                className={activeActivitySeries.includes(series.key) ? "active" : ""}
                aria-pressed={activeActivitySeries.includes(series.key)}
                onClick={() => setActiveActivitySeries(current => current.includes(series.key)
                  ? current.filter(key => key !== series.key) : [...current, series.key])}>
                <i style={{ backgroundColor: series.color }}/>{series.label}
              </button>)}
            </div>
            {!activeActivitySeries.length ? <p className="chart-empty">Select a metric above to show it on the chart.</p> : <div className="activity-plot">
              <ResponsiveContainer width="100%" height={235}>
                <ComposedChart data={chartPoints} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                  <CartesianGrid stroke="#edf1ee" strokeDasharray="3 4" vertical={false}/>
                  <XAxis dataKey="date" tickFormatter={value => new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" })}
                    tick={{ fill: "#87938b", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={22}/>
                  <YAxis allowDecimals={false} width={34} tick={{ fill: "#87938b", fontSize: 10 }} tickLine={false} axisLine={false}/>
                  <Tooltip labelFormatter={value => new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" })}
                    formatter={(value, name) => [Number(value).toLocaleString(), activitySeries.find(series => series.key === name)?.label || String(name)]}
                    contentStyle={{ border: "1px solid #dfe8e1", borderRadius: 10, boxShadow: "0 8px 24px #173b2418", fontSize: 12 }}/>
                  {activeActivitySeries.includes("leads") && <Area type="monotone" dataKey="leads" name="leads" stroke="#16843c" strokeWidth={2.5} fill="#16843c" fillOpacity={0.12} activeDot={{ r: 5 }} connectNulls/>}
                  {activitySeries.filter(series => series.key !== "leads" && activeActivitySeries.includes(series.key)).map(series =>
                    <Line key={series.key} type="monotone" dataKey={series.key} name={series.key} stroke={series.color} strokeWidth={2.2} dot={false} activeDot={{ r: 4 }} connectNulls/>
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            </div>}
            {chartPoints.length > 0 && chartPoints.every(point => !point.leads && !point.replies && !point.sent && !point.queued && !point.bounced) && <p className="chart-empty">No activity in this period yet.</p>}
          </>}
        </article>
        <article className="dashboard-chart-card status-chart-card">
          <div className="dashboard-chart-heading"><div><h3>Email task status</h3><p>Each sequence step counts as one email task. Waiting tasks belong to leads synced to Instantly.</p></div></div>
          {activity?.available === false ? <p className="chart-empty">Email status details are temporarily unavailable.</p> : emailStatusTotal === 0 ? <p className="chart-empty">Personalized email activity will appear here.</p> : <div className="email-status-chart">
            <div className="email-donut-wrap"><ResponsiveContainer width="100%" height="100%">
              <PieChart><Pie data={ringSegments} dataKey="count" nameKey="status" innerRadius={43} outerRadius={59} paddingAngle={2} stroke="none"
                onClick={(_, index) => { const status = ringSegments[index]?.status; if (status) setSelectedEmailStatus(current => current === status ? "" : status); }}>
                {ringSegments.map(item => <Cell key={item.status} fill={item.color} opacity={!selectedEmailStatus || selectedEmailStatus === item.status ? 1 : 0.24}/>)}</Pie>
                <Tooltip formatter={(value, name) => [Number(value).toLocaleString(), formatStatus(String(name))]}
                  contentStyle={{ border: "1px solid #dfe8e1", borderRadius: 10, boxShadow: "0 8px 24px #173b2418", fontSize: 12 }}/>
              </PieChart>
            </ResponsiveContainer><div className="email-status-total"><b>{emailStatusTotal.toLocaleString()}</b><small>Email tasks</small></div></div>
            <div className="email-status-legend">{ringSegments.map(item => <button type="button" key={item.status}
              className={selectedEmailStatus && selectedEmailStatus !== item.status ? "muted" : ""}
              aria-pressed={selectedEmailStatus === item.status}
              onClick={() => setSelectedEmailStatus(current => current === item.status ? "" : item.status)}>
              <span><i style={{ backgroundColor: item.color }}/>{formatStatus(item.status)}</span><b>{item.count.toLocaleString()}</b></button>)}</div>
          </div>}
          {selectedEmailStatus && emailStatuses.some(item => item.status === selectedEmailStatus) && <p className="chart-selection-note">
            {formatStatus(selectedEmailStatus)}: {emailStatuses.find(item => item.status === selectedEmailStatus)?.count.toLocaleString()} emails · click again to clear
          </p>}
        </article>
      </div>}
      {summary && <article className="dashboard-chart-card bounce-activity-card">
        <div className="dashboard-chart-heading"><div><h3>Email bounce activity</h3>
          <p>Undelivered emails and addresses blocked from future campaigns</p></div></div>
        {summary.bounce_activity?.available === false ? <p className="chart-empty">Bounce details are temporarily unavailable. Refresh after the database update is applied.</p>
          : !summary.bounce_activity?.recent?.length ? <p className="chart-empty">No bounced emails have been reported.</p>
            : <div className="table"><table><thead><tr><th>Business / email</th><th>Campaign</th><th>Type</th><th>Reason</th><th>Received</th></tr></thead><tbody>
              {summary.bounce_activity.recent.map(item => <tr key={item.event_key}>
                <td>{item.business_name || "Unmatched lead"}<br/><small>{item.email || "Email not provided"}</small></td>
                <td>{item.campaign_name || "Unmatched campaign"}</td>
                <td>{item.bounce_type === "hard" ? "Hard · blocked" : item.bounce_type === "soft" ? "Temporary" : "Unknown · blocked for review"}</td>
                <td title={item.reason || "No reason supplied"}>{item.reason || "No reason supplied"}</td>
                <td>{new Date(item.event_at).toLocaleString()}</td>
              </tr>)}
            </tbody></table></div>}
      </article>}
      <div className="dashboard-links">
        <button type="button" onClick={() => onNavigate("Campaigns")}>Campaigns →</button>
        <button type="button" onClick={() => onNavigate("Human Approval")}>Human Approval →</button>
        <button type="button" onClick={() => onNavigate("Lead Replies")}>Lead Replies →</button>
      </div>
    </section>
  );
}
