"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { StatusBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { api, ApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";

const JOIN_LINK_DISPLAY = "None (simulated — no join URL)";

export default function BookingsPage() {
  const { data, loading, error, reload } = useAsync(() => api.bookings(), []);
  const {
    data: avail,
    loading: availLoading,
    reload: reloadAvail,
  } = useAsync(() => api.availability(12), []);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [showAvail, setShowAvail] = useState(true);

  const cancelBooking = async (id: number, ref: string) => {
    if (!window.confirm(`Cancel booking ${ref}?`)) return;
    setBusyId(id);
    try {
      await api.cancelBooking(id);
      toast.success("Booking cancelled");
      void reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Cancel failed");
    } finally {
      setBusyId(null);
    }
  };

  const reschedule = async (id: number) => {
    setBusyId(id);
    try {
      await api.rescheduleBooking(id);
      toast.success("Reschedule requested");
      void reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Reschedule failed");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Bookings"
        description="Consultation slots and simulated calendar holds. Join links are never generated in demo mode."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => setShowAvail((s) => !s)}>
              {showAvail ? "Hide" : "Show"} availability
            </Button>
            <Button variant="outline" size="sm" onClick={() => void reload()}>
              Refresh bookings
            </Button>
          </>
        }
      />

      {showAvail ? (
        <Card className="mb-4 shadow-none">
          <CardHeader className="flex-row items-center justify-between py-3">
            <CardTitle className="text-sm">Calendar availability (simulated)</CardTitle>
            <Button variant="outline" size="sm" onClick={() => void reloadAvail()}>
              Refresh slots
            </Button>
          </CardHeader>
          <CardContent>
            {availLoading ? <Skeleton className="h-20 w-full" /> : null}
            {!availLoading && (avail?.items || []).length === 0 ? (
              <p className="text-sm text-slate-500">No open slots returned.</p>
            ) : (
              <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {(avail?.items || []).map((slot) => (
                  <li
                    key={slot.slot_public_id}
                    className="rounded-md border border-slate-200 px-3 py-2 text-sm"
                  >
                    <span>{fmtDate(slot.starts_at)}</span>
                    <span className="text-slate-400"> → </span>
                    <span>{fmtDate(slot.ends_at)}</span>
                    <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs uppercase">{slot.status}</span>
                    {slot.timezone ? (
                      <span className="ml-2 text-xs text-slate-400">{slot.timezone}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : null}

      {loading ? <Skeleton className="h-64 w-full" /> : null}
      {error ? <EmptyState title="Failed to load bookings" description={error} /> : null}

      {!loading && !error && data ? (
        (data.items || []).length === 0 ? (
          <EmptyState title="No bookings yet" description="Hot leads may create pending bookings via automation." />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Reference</TableHead>
                  <TableHead>Lead</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Starts</TableHead>
                  <TableHead>Timezone</TableHead>
                  <TableHead>Meeting label</TableHead>
                  <TableHead>Join link</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((b) => (
                  <TableRow key={b.id}>
                    <TableCell className="font-mono text-xs">{b.booking_reference}</TableCell>
                    <TableCell>
                      <Link href={`/leads/${b.lead_id}`} className="text-indigo-700 hover:underline">
                        #{b.lead_id}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={b.status} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-xs">{fmtDate(b.starts_at)}</TableCell>
                    <TableCell className="text-xs">{b.timezone}</TableCell>
                    <TableCell className="max-w-[200px] truncate text-xs">{b.simulated_meeting_label}</TableCell>
                    <TableCell className="text-xs text-slate-500">{JOIN_LINK_DISPLAY}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busyId === b.id}
                          onClick={() => void cancelBooking(b.id, b.booking_reference)}
                        >
                          Cancel
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busyId === b.id}
                          onClick={() => void reschedule(b.id)}
                        >
                          Reschedule
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )
      ) : null}
    </div>
  );
}