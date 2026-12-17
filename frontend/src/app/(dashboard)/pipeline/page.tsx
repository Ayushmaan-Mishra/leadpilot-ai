"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { ScoreBadge, StatusBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api, ApiError } from "@/lib/api";
import type { Lead } from "@/lib/types";

const PIPELINE_COLUMNS = [
  "NEW",
  "QUALIFYING",
  "AWAITING_CLARIFICATION",
  "SCORED",
  "FOLLOW_UP_SENT",
  "BOOKING_PENDING",
  "MEETING_BOOKED",
  "HUMAN_REVIEW",
  "PARKED",
  "CLOSED",
] as const;

const TERMINAL_STATUSES = ["OPTED_OUT", "ERROR"];

const ALL_MOVE_TARGETS = [...PIPELINE_COLUMNS, ...TERMINAL_STATUSES];

function columnLabel(status: string): string {
  if (status === "CLOSED") return "Closed (+ opted out / error)";
  return status.replace(/_/g, " ");
}

function leadColumn(status: string): string {
  if (TERMINAL_STATUSES.includes(status)) return "CLOSED";
  if (PIPELINE_COLUMNS.includes(status as (typeof PIPELINE_COLUMNS)[number])) return status;
  return "CLOSED";
}

function PipelineCard({
  lead,
  onMoved,
}: {
  lead: Lead;
  onMoved: () => void;
}) {
  const [target, setTarget] = useState(lead.status);
  const [moving, setMoving] = useState(false);

  const move = async () => {
    if (target === lead.status) return;
    setMoving(true);
    try {
      await api.patchStatus(lead.id, target, "pipeline_move");
      toast.success(`Moved to ${target}`);
      onMoved();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Move failed";
      toast.error(msg);
    } finally {
      setMoving(false);
    }
  };

  return (
    <Card className="shadow-none border-slate-200">
      <CardContent className="space-y-2 p-3">
        <Link href={`/leads/${lead.id}`} className="block hover:opacity-90">
          <div className="font-medium text-sm text-indigo-700">{lead.customer_name || "Unnamed"}</div>
          <div className="text-xs text-slate-500">{lead.company || "—"}</div>
          <div className="mt-2 flex flex-wrap items-center gap-1">
            <ScoreBadge label={lead.score_label} />
            {TERMINAL_STATUSES.includes(lead.status) ? (
              <StatusBadge status={lead.status} />
            ) : null}
          </div>
          <div className="mt-1 text-[11px] text-slate-500">Owner: {lead.owner || "—"}</div>
        </Link>
        <div className="flex gap-1 border-t border-slate-100 pt-2">
          <select
            className="h-7 min-w-0 flex-1 rounded border border-slate-200 bg-white px-1 text-[10px]"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            onClick={(e) => e.stopPropagation()}
          >
            {ALL_MOVE_TARGETS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <Button
            size="sm"
            variant="outline"
            className="h-7 px-2 text-[10px]"
            disabled={moving || target === lead.status}
            onClick={(e) => {
              e.preventDefault();
              void move();
            }}
          >
            Move
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function PipelinePage() {
  const { data, loading, error, reload } = useAsync(() => api.leads({ limit: 200 }), []);

  const grouped = useMemo(() => {
    const map: Record<string, Lead[]> = {};
    for (const col of PIPELINE_COLUMNS) map[col] = [];
    for (const l of data?.items || []) {
      const col = leadColumn(l.status);
      if (!map[col]) map[col] = [];
      map[col].push(l);
    }
    return map;
  }, [data]);

  return (
    <div>
      <PageHeader
        title="Pipeline"
        description="Kanban view of lead lifecycle statuses. Moves call the live status API — failures are shown, not silently applied."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      {loading ? <Skeleton className="h-96 w-full" /> : null}
      {error ? <EmptyState title="Failed to load pipeline" description={error} /> : null}

      {!loading && !error && data ? (
        <div className="flex gap-3 overflow-x-auto pb-4">
          {PIPELINE_COLUMNS.map((status) => {
            const items = grouped[status] || [];
            return (
              <div
                key={status}
                className="flex w-64 shrink-0 flex-col rounded-lg border border-slate-200 bg-slate-50/80"
              >
                <div className="border-b border-slate-200 px-3 py-2">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    {columnLabel(status)}
                  </div>
                  <div className="text-[11px] text-slate-400">{items.length} lead(s)</div>
                </div>
                <div className="flex max-h-[calc(100vh-220px)] flex-col gap-2 overflow-y-auto p-2">
                  {items.length === 0 ? (
                    <p className="py-6 text-center text-xs text-slate-400">Empty</p>
                  ) : (
                    items.map((lead) => (
                      <PipelineCard key={lead.id} lead={lead} onMoved={() => void reload()} />
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}