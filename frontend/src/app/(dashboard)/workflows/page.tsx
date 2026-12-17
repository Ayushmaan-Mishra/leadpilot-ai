"use client";

import { useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { AuditLog } from "@/lib/types";

const STAGES = [
  { id: "ingest", label: "Ingest webhook" },
  { id: "qualify", label: "Qualify & extract" },
  { id: "score", label: "Score lead" },
  { id: "route", label: "Route decision" },
];

const BRANCHES = [
  { label: "Needs clarification", target: "Clarifying questions" },
  { label: "Human review", target: "HUMAN_REVIEW queue" },
  { label: "Opt-out detected", target: "OPTED_OUT" },
  { label: "Hot → booking", target: "BOOKING_PENDING / MEETING_BOOKED" },
  { label: "Warm follow-up", target: "FOLLOW_UP_SENT" },
  { label: "Cold park", target: "PARKED" },
  { label: "Stage failure", target: "ERROR + retry" },
];

function PayloadDetail({ log }: { log: AuditLog }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => setOpen((o) => !o)}>
        {open ? "Hide" : "Show"} JSON
      </Button>
      {open && log.payload ? (
        <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-slate-900 p-3 text-[11px] text-slate-100">
          {JSON.stringify(log.payload, null, 2)}
        </pre>
      ) : null}
    </div>
  );
}

export default function WorkflowsPage() {
  const { data, loading, error, reload } = useAsync(() => api.auditLogs(50, 0), []);
  const [selected, setSelected] = useState<AuditLog | null>(null);

  const items = data?.items || [];

  return (
    <div>
      <PageHeader
        title="Workflows"
        description="LangGraph-style qualification pipeline (conceptual). Execution history comes from audit logs — timings are not invented."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh executions
          </Button>
        }
      />

      <Card className="mb-4 shadow-none">
        <CardHeader>
          <CardTitle className="text-sm">Pipeline stages & conditional branches</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap items-center gap-2">
            {STAGES.map((s, i) => (
              <div key={s.id} className="flex items-center gap-2">
                <span className="rounded-md border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-medium text-indigo-800">
                  {s.label}
                </span>
                {i < STAGES.length - 1 ? (
                  <span className="text-slate-400" aria-hidden>
                    →
                  </span>
                ) : null}
              </div>
            ))}
          </div>
          <ul className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {BRANCHES.map((b) => (
              <li
                key={b.label}
                className="rounded-md border border-dashed border-slate-200 bg-slate-50/50 px-3 py-2 text-xs"
              >
                <span className="font-medium text-slate-700">{b.label}</span>
                <span className="text-slate-400"> → </span>
                <span className="text-slate-600">{b.target}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Recent executions (audit log)</CardTitle>
          </CardHeader>
          <CardContent>
            {loading ? <Skeleton className="h-48 w-full" /> : null}
            {error ? <EmptyState title="Failed to load audit logs" description={error} /> : null}
            {!loading && !error && items.length === 0 ? (
              <EmptyState title="No executions logged yet" />
            ) : null}
            {!loading && !error ? (
              <ul className="max-h-[420px] space-y-1 overflow-y-auto">
                {items.map((log) => (
                  <li key={log.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(log)}
                      className={`w-full rounded-md border px-3 py-2 text-left text-sm hover:bg-slate-50 ${
                        selected?.id === log.id ? "border-indigo-300 bg-indigo-50/50" : "border-slate-100"
                      }`}
                    >
                      <div className="font-medium">{log.event_type}</div>
                      <div className="text-xs text-slate-500">{log.summary}</div>
                      <div className="text-[11px] text-slate-400">
                        {fmtDate(log.created_at)}
                        {log.lead_id != null ? ` · lead #${log.lead_id}` : ""}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Execution detail</CardTitle>
          </CardHeader>
          <CardContent>
            {!selected ? (
              <EmptyState title="Select an execution" description="Choose a row to inspect payload JSON." />
            ) : (
              <div className="space-y-2 text-sm">
                <div>
                  <span className="text-slate-500">Event:</span> {selected.event_type}
                </div>
                <div>
                  <span className="text-slate-500">Summary:</span> {selected.summary}
                </div>
                <div className="text-xs text-slate-400">
                  ID {selected.id}
                  {selected.correlation_id ? ` · ${selected.correlation_id}` : ""}
                </div>
                <PayloadDetail log={selected} />
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}