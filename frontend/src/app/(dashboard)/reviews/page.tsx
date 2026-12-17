"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { api, ApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { ReviewItem } from "@/lib/types";

function ReviewCard({ item, onDone }: { item: ReviewItem; onDone: () => void }) {
  const [owner, setOwner] = useState(item.assigned_owner || "");
  const [notes, setNotes] = useState("");
  const [correctedLabel, setCorrectedLabel] = useState("");
  const [busy, setBusy] = useState(false);

  const accept = async () => {
    if (!owner.trim()) {
      toast.error("Enter an owner to accept handover.");
      return;
    }
    setBusy(true);
    try {
      await api.acceptReview(item.id, owner.trim(), notes || undefined);
      toast.success("Handover accepted");
      onDone();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Accept failed");
    } finally {
      setBusy(false);
    }
  };

  const resolve = async (status: string) => {
    setBusy(true);
    try {
      await api.resolveReview(item.id, {
        status,
        resolution_notes: notes || undefined,
        assigned_owner: owner.trim() || undefined,
        corrected_score_label: correctedLabel.trim() || undefined,
      });
      toast.success("Review resolved");
      onDone();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Resolve failed");
    } finally {
      setBusy(false);
    }
  };

  const isOpen = item.status === "open" || item.status === "pending";

  return (
    <Card className="shadow-none border-slate-200">
      <CardContent className="space-y-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="font-medium">
              Review #{item.id} ·{" "}
              <Link href={`/leads/${item.lead_id}`} className="text-indigo-700 hover:underline">
                Lead #{item.lead_id}
              </Link>
            </div>
            <p className="mt-1 text-sm text-slate-600">{item.reason}</p>
            <p className="mt-1 text-xs text-slate-400">
              {item.priority} priority · {fmtDate(item.created_at)}
              {item.correlation_id ? ` · ${item.correlation_id}` : ""}
            </p>
          </div>
          <Badge variant="outline">{item.status}</Badge>
        </div>

        {item.resolution_notes ? (
          <p className="rounded bg-slate-50 px-2 py-1 text-xs text-slate-600">
            Previous notes: {item.resolution_notes}
          </p>
        ) : null}

        {isOpen ? (
          <>
            <Input
              placeholder="Assigned owner"
              value={owner}
              onChange={(e) => setOwner(e.target.value)}
            />
            <Textarea
              placeholder="Resolution / handover notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={2}
            />
            <Input
              placeholder="Optional corrected score label (e.g. Warm)"
              value={correctedLabel}
              onChange={(e) => setCorrectedLabel(e.target.value)}
            />
            <p className="text-[11px] text-slate-500">
              Feedback captured here is stored for audit only — it does not retrain or update the
              qualification model.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                className="bg-indigo-600 hover:bg-indigo-500"
                disabled={busy}
                onClick={() => void accept()}
              >
                Accept handover
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void resolve("resolved")}>
                Resolve
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void resolve("dismissed")}>
                Dismiss
              </Button>
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}

export default function ReviewsPage() {
  const [tab, setTab] = useState<"open" | "all">("open");
  const statusFilter = tab === "open" ? "open" : null;
  const { data, loading, error, reload } = useAsync(() => api.reviews(statusFilter), [tab]);

  const items = data?.items || [];

  return (
    <div>
      <PageHeader
        title="Human review"
        description="Escalations requiring manual judgment. Resolution notes are audit-only and do not retrain the model."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      <Tabs value={tab} onValueChange={(v) => setTab(v as "open" | "all")}>
        <TabsList>
          <TabsTrigger value="open">Open</TabsTrigger>
          <TabsTrigger value="all">All</TabsTrigger>
        </TabsList>
        <TabsContent value={tab} className="mt-4">
          {loading ? <Skeleton className="h-48 w-full" /> : null}
          {error ? <EmptyState title="Failed to load reviews" description={error} /> : null}
          {!loading && !error && items.length === 0 ? (
            <EmptyState title="No reviews in this filter" />
          ) : null}
          {!loading && !error ? (
            <div className="space-y-3">
              {items.map((item) => (
                <ReviewCard key={item.id} item={item} onDone={() => void reload()} />
              ))}
            </div>
          ) : null}
        </TabsContent>
      </Tabs>
    </div>
  );
}