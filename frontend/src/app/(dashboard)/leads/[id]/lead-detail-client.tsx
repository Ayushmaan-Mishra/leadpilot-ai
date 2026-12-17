"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { ScoreBadge, StatusBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { ApiError, api } from "@/lib/api";
import { fmtDate, fmtPct, fmtScore } from "@/lib/format";

const RUBRIC = [
  { key: "business_requirement", label: "Business requirement", max: 30 },
  { key: "budget", label: "Budget", max: 25 },
  { key: "timeline", label: "Timeline", max: 20 },
  { key: "decision_authority", label: "Decision authority", max: 15 },
  { key: "service_fit", label: "Service fit", max: 10 },
];

export function LeadDetailClient() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const router = useRouter();
  const [owner, setOwner] = useState("");
  const [status, setStatus] = useState("");
  const [actionType, setActionType] = useState("send_follow_up");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);

  const leadQ = useAsync(() => api.lead(id), [id]);
  const actQ = useAsync(() => api.leadActivities(id), [id]);
  const msgQ = useAsync(() => api.leadConversation(id), [id]);
  const scoresQ = useAsync(() => api.leadScores(id), [id]);
  const actionsQ = useAsync(() => api.leadActions(id), [id]);
  const bookingsQ = useAsync(() => api.bookings(id), [id]);

  const reloadAll = async () => {
    await Promise.all([leadQ.reload(), actQ.reload(), msgQ.reload(), scoresQ.reload(), actionsQ.reload(), bookingsQ.reload()]);
  };

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      await reloadAll();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  if (leadQ.loading) return <Skeleton className="h-96 w-full" />;
  if (leadQ.error || !leadQ.data) {
    return <EmptyState title="Lead not found" description={leadQ.error || undefined} />;
  }

  const lead = leadQ.data;
  const fields = (lead.extracted_fields || {}) as Record<string, unknown>;
  const signals = (lead.signals || {}) as Record<string, unknown>;
  const contributions = Array.isArray(signals.contributions)
    ? (signals.contributions as { name?: string; signal?: string; points?: number; max?: number; rationale?: string }[])
    : [];

  return (
    <div>
      <PageHeader
        title={lead.customer_name || `Lead #${lead.id}`}
        description={`${lead.company || "No company"} · ${lead.primary_source} · ${lead.public_id}`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => router.push(`/conversations?lead=${lead.id}`)}>
              Conversation
            </Button>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => void reloadAll()}>
              Refresh
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap gap-2">
        <ScoreBadge label={lead.score_label} />
        <StatusBadge status={lead.status} />
        {lead.opted_out ? <StatusBadge status="OPTED_OUT" /> : null}
        <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-xs">
          Score {fmtScore(lead.numerical_score)} · Conf {fmtPct(lead.confidence)}
        </span>
        {lead.routing_decision ? (
          <span className="rounded-md border border-indigo-100 bg-indigo-50 px-2 py-0.5 text-xs text-indigo-700">
            Route: {lead.routing_decision}
          </span>
        ) : null}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="shadow-none lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-sm">Customer & enquiry</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="grid gap-2 sm:grid-cols-2">
              <div><span className="text-slate-500">Email:</span> {lead.email || "—"}</div>
              <div><span className="text-slate-500">Phone:</span> {lead.phone || "—"}</div>
              <div><span className="text-slate-500">Instagram:</span> {lead.instagram_username || lead.instagram_user_id || "—"}</div>
              <div><span className="text-slate-500">Location:</span> {lead.location || "—"}</div>
              <div><span className="text-slate-500">Owner:</span> {lead.owner || "Unassigned"}</div>
              <div><span className="text-slate-500">Sources:</span> {(lead.sources || []).join(", ") || lead.primary_source}</div>
            </div>
            <div>
              <div className="mb-1 text-xs font-medium uppercase text-slate-500">Original enquiry</div>
              <pre className="whitespace-pre-wrap rounded-md border border-slate-100 bg-slate-50 p-3 text-sm">
                {lead.original_enquiry || "—"}
              </pre>
            </div>
            <div>
              <div className="mb-1 text-xs font-medium uppercase text-slate-500">Scoring reason</div>
              <p className="text-sm text-slate-700">{lead.score_reason || "—"}</p>
            </div>
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Actions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex gap-2">
              <Input placeholder="Owner" value={owner} onChange={(e) => setOwner(e.target.value)} />
              <Button
                size="sm"
                disabled={busy || !owner}
                onClick={() => void run(() => api.patchOwner(id, owner), "Owner updated")}
              >
                Assign
              </Button>
            </div>
            <div className="flex gap-2">
              <Input placeholder="Status e.g. SCORED" value={status} onChange={(e) => setStatus(e.target.value)} />
              <Button
                size="sm"
                variant="outline"
                disabled={busy || !status}
                onClick={() => void run(() => api.patchStatus(id, status), "Status updated")}
              >
                Update
              </Button>
            </div>
            <Button
              size="sm"
              variant="outline"
              className="w-full"
              disabled={busy}
              onClick={() => void run(() => api.rescore(id, "dashboard rescore"), "Rescored")}
            >
              Rescore
            </Button>
            <div className="flex gap-2">
              <select
                className="h-8 flex-1 rounded-md border border-slate-200 px-2 text-sm"
                value={actionType}
                onChange={(e) => setActionType(e.target.value)}
              >
                <option value="book_meeting">book_meeting</option>
                <option value="send_follow_up">send_follow_up</option>
                <option value="ask_clarification">ask_clarification</option>
                <option value="nurture">nurture</option>
                <option value="park">park</option>
                <option value="human_review">human_review</option>
                <option value="suppress_communication">suppress_communication</option>
              </select>
              <Button
                size="sm"
                disabled={busy || lead.opted_out}
                onClick={() =>
                  void run(() => api.executeAction(id, actionType), `Action ${actionType}`)}
              >
                Execute
              </Button>
            </div>
            <Button
              size="sm"
              variant="destructive"
              className="w-full"
              disabled={busy || lead.opted_out}
              onClick={() => {
                if (confirm("Opt out this lead? Automated messaging will be suppressed.")) {
                  void run(() => api.optOut(id), "Lead opted out");
                }
              }}
            >
              Opt out
            </Button>
            <Textarea
              placeholder="Feedback notes (does not retrain the model)"
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
            />
            <Button
              size="sm"
              variant="outline"
              className="w-full"
              disabled={busy || !feedback}
              onClick={() =>
                void run(
                  () =>
                    api.feedback(id, {
                      feedback_type: "dashboard_note",
                      notes: feedback,
                      payload: { source: "lead_detail" },
                    }),
                  "Feedback saved",
                )}
            >
              Submit feedback
            </Button>
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Qualification fields</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="max-h-80 overflow-auto rounded-md bg-slate-50 p-3 text-xs">
              {JSON.stringify(fields, null, 2)}
            </pre>
            {Array.isArray(fields.missing_critical_information) &&
            (fields.missing_critical_information as unknown[]).length > 0 ? (
              <p className="mt-2 text-xs text-amber-700">
                Missing: {(fields.missing_critical_information as string[]).join(", ")}
              </p>
            ) : null}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Scoring rubric breakdown</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {RUBRIC.map((r) => {
              const hit = contributions.find(
                (c) =>
                  (c.name || c.signal || "").toLowerCase().includes(r.key.split("_")[0]) ||
                  (c.name || c.signal || "") === r.key,
              );
              const pts = hit?.points ?? null;
              const width = pts === null ? 0 : Math.min(100, (Number(pts) / r.max) * 100);
              return (
                <div key={r.key}>
                  <div className="mb-1 flex justify-between text-xs">
                    <span>{r.label}</span>
                    <span className="tabular-nums text-slate-500">
                      {pts === null ? "—" : pts} / {r.max}
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100">
                    <div className="h-2 rounded-full bg-indigo-500" style={{ width: `${width}%` }} />
                  </div>
                </div>
              );
            })}
            {contributions.length === 0 ? (
              <p className="text-xs text-slate-500">
                Detailed contributions unavailable for this lead — totals still come from scoring_v1.
              </p>
            ) : null}
            <div className="text-xs text-slate-500">Evidence:</div>
            <pre className="max-h-40 overflow-auto rounded-md bg-slate-50 p-2 text-[11px]">
              {JSON.stringify(lead.evidence || [], null, 2)}
            </pre>
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Conversation</CardTitle>
          </CardHeader>
          <CardContent className="max-h-80 space-y-2 overflow-auto">
            {(msgQ.data?.items || []).length === 0 ? (
              <EmptyState title="No messages" />
            ) : (
              msgQ.data!.items.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-md border px-3 py-2 text-sm ${
                    m.direction === "outbound" ? "border-indigo-100 bg-indigo-50" : "border-slate-100 bg-white"
                  }`}
                >
                  <div className="mb-1 text-[11px] text-slate-500">
                    {m.direction} · {fmtDate(m.created_at)}
                    {m.simulated ? " · simulated" : ""}
                  </div>
                  <div className="whitespace-pre-wrap">{m.body}</div>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Activity timeline</CardTitle>
          </CardHeader>
          <CardContent className="max-h-80 space-y-2 overflow-auto">
            {(actQ.data?.items || []).map((a) => (
              <div key={a.id} className="rounded-md border border-slate-100 px-3 py-2 text-sm">
                <div className="font-medium">{a.summary}</div>
                <div className="text-[11px] text-slate-500">
                  {a.activity_type} · {fmtDate(a.created_at)}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Bookings (simulated)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(bookingsQ.data?.items || []).length === 0 ? (
              <EmptyState title="No bookings" />
            ) : (
              bookingsQ.data!.items.map((b) => (
                <div key={b.id} className="rounded-md border border-slate-100 p-3">
                  <div className="font-medium">{b.booking_reference}</div>
                  <div className="text-xs text-slate-500">
                    {b.status} · {fmtDate(b.starts_at)} · {b.timezone}
                  </div>
                  <div className="mt-1 text-xs text-amber-800">{b.simulated_meeting_label}</div>
                  <div className="text-xs text-slate-500">Join link: none (simulated)</div>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Outbound actions & score history</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {(actionsQ.data?.items || []).map((a) => (
              <div key={a.id} className="rounded border border-slate-100 p-2">
                #{a.id} {a.action_type} · {a.status}
                {a.suppression_reason ? ` · ${a.suppression_reason}` : ""}
              </div>
            ))}
            {(scoresQ.data?.items || []).slice(0, 5).map((s, i) => (
              <pre key={i} className="overflow-auto rounded bg-slate-50 p-2">
                {JSON.stringify(s, null, 2)}
              </pre>
            ))}
            <Link href="/audit" className="text-indigo-600 hover:underline">
              Open audit logs →
            </Link>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
