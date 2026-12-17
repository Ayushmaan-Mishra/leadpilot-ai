"use client";

import { useMemo, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useAsync } from "@/hooks/use-async";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { AuditLog } from "@/lib/types";

const PAGE_SIZE = 50;

function ExpandablePayload({ payload }: { payload: Record<string, unknown> | null }) {
  const [open, setOpen] = useState(false);
  if (!payload) return <span className="text-slate-400">—</span>;
  return (
    <div>
      <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => setOpen((o) => !o)}>
        {open ? "Hide" : "View"}
      </Button>
      {open ? (
        <pre className="mt-1 max-h-40 overflow-auto rounded bg-slate-900 p-2 text-[10px] text-slate-100">
          {JSON.stringify(payload, null, 2)}
        </pre>
      ) : null}
    </div>
  );
}

export default function AuditPage() {
  const [offset, setOffset] = useState(0);
  const [eventFilter, setEventFilter] = useState("");
  const { data, loading, error, reload } = useAsync(
    () => api.auditLogs(PAGE_SIZE, offset),
    [offset],
  );

  const filtered = useMemo(() => {
    const items = data?.items || [];
    const q = eventFilter.trim().toLowerCase();
    if (!q) return items;
    return items.filter((log) => log.event_type.toLowerCase().includes(q));
  }, [data, eventFilter]);

  return (
    <div>
      <PageHeader
        title="Audit log"
        description="Immutable event trail. Filter by event type on the current page of results."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Input
          className="max-w-xs"
          placeholder="Filter event_type (client-side)"
          value={eventFilter}
          onChange={(e) => setEventFilter(e.target.value)}
        />
        <span className="text-xs text-slate-500">
          Showing {filtered.length} of {data?.items?.length ?? 0} rows (offset {offset})
        </span>
      </div>

      {loading ? <Skeleton className="h-64 w-full" /> : null}
      {error ? <EmptyState title="Failed to load audit logs" description={error} /> : null}

      {!loading && !error ? (
        <>
          {filtered.length === 0 ? (
            <EmptyState title="No matching events" />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>ID</TableHead>
                    <TableHead>Event type</TableHead>
                    <TableHead>Summary</TableHead>
                    <TableHead>Lead</TableHead>
                    <TableHead>Correlation</TableHead>
                    <TableHead>Created</TableHead>
                    <TableHead>Payload</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filtered.map((log: AuditLog) => (
                    <TableRow key={log.id}>
                      <TableCell className="text-xs">{log.id}</TableCell>
                      <TableCell className="font-mono text-xs">{log.event_type}</TableCell>
                      <TableCell className="max-w-[240px] truncate text-sm">{log.summary}</TableCell>
                      <TableCell className="text-xs">{log.lead_id ?? "—"}</TableCell>
                      <TableCell className="max-w-[120px] truncate font-mono text-[10px]">
                        {log.correlation_id ?? "—"}
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-xs">{fmtDate(log.created_at)}</TableCell>
                      <TableCell>
                        <ExpandablePayload payload={log.payload} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          <div className="mt-3 flex justify-end gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={(data?.items?.length ?? 0) < PAGE_SIZE}
              onClick={() => setOffset((o) => o + PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      ) : null}
    </div>
  );
}