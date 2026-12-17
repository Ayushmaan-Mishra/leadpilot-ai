"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api, ApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";

export default function ErrorsPage() {
  const { data, loading, error, reload } = useAsync(() => api.errors(), []);
  const [retrying, setRetrying] = useState<number | null>(null);
  const [processing, setProcessing] = useState(false);

  const retry = async (id: number) => {
    setRetrying(id);
    try {
      await api.retryError(id);
      toast.success("Retry queued");
      void reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Retry failed");
    } finally {
      setRetrying(null);
    }
  };

  const processPending = async () => {
    setProcessing(true);
    try {
      await api.processPending();
      toast.success("Pending actions processed");
      void reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Process failed");
    } finally {
      setProcessing(false);
    }
  };

  const items = data?.items || [];

  return (
    <div>
      <PageHeader
        title="Error queue"
        description="Pipeline failures with sanitised messages from the API. No raw stack traces are shown in the UI."
        actions={
          <>
            <Button variant="outline" size="sm" disabled={processing} onClick={() => void processPending()}>
              {processing ? "Processing…" : "Process pending actions"}
            </Button>
            <Button variant="outline" size="sm" onClick={() => void reload()}>
              Refresh
            </Button>
          </>
        }
      />

      {loading ? <Skeleton className="h-64 w-full" /> : null}
      {error ? <EmptyState title="Failed to load errors" description={error} /> : null}

      {!loading && !error && items.length === 0 ? (
        <EmptyState title="No errors recorded" description="Failed stages will appear here with retry eligibility." />
      ) : null}

      {!loading && !error ? (
        <div className="space-y-3">
          {items.map((e) => (
            <Card key={e.id} className="shadow-none border-slate-200">
              <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">Error #{e.id}</span>
                    <Badge variant="outline">{e.error_category}</Badge>
                    <Badge variant="outline">{e.resolution_status}</Badge>
                    {e.retry_eligible ? (
                      <Badge className="bg-amber-50 text-amber-800" variant="outline">
                        Retry eligible
                      </Badge>
                    ) : null}
                  </div>
                  <p className="mt-2 text-sm text-slate-700">{e.error_message}</p>
                  <p className="mt-2 text-xs text-slate-500">
                    Stage: {e.failed_stage} · Retries {e.retry_count}/{e.max_retries}
                    {e.lead_id != null ? (
                      <>
                        {" "}
                        ·{" "}
                        <Link href={`/leads/${e.lead_id}`} className="text-indigo-700 hover:underline">
                          Lead #{e.lead_id}
                        </Link>
                      </>
                    ) : null}
                    {e.correlation_id ? ` · ${e.correlation_id}` : ""}
                  </p>
                  <p className="text-xs text-slate-400">{fmtDate(e.created_at)}</p>
                </div>
                {e.retry_eligible ? (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={retrying === e.id}
                    onClick={() => void retry(e.id)}
                  >
                    {retrying === e.id ? "Retrying…" : "Retry"}
                  </Button>
                ) : null}
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </div>
  );
}