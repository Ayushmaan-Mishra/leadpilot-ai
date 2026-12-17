"use client";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

const PLACEHOLDER_METRICS = ["Precision (macro)", "Recall (macro)", "F1 (macro)", "Agreement rate"];

export default function EvaluationPage() {
  return (
    <div>
      <PageHeader
        title="Evaluation"
        description="Offline scoring benchmarks will surface here after Phase 6 runs batch evaluation."
      />

      <EmptyState
        title="Evaluation has not been run"
        description="No /evaluation/reports/*.json artifacts are loaded in this build. Structure below is reserved for Phase 6 results."
      />

      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {PLACEHOLDER_METRICS.map((label) => (
          <Card key={label} className="shadow-none opacity-60">
            <CardContent className="pt-4">
              <div className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</div>
              <div className="mt-2 h-8 rounded bg-slate-100" />
              <p className="mt-2 text-[11px] text-slate-400">Awaiting Phase 6 results</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card className="mt-6 shadow-none opacity-60">
        <CardHeader>
          <CardTitle className="text-sm text-slate-500">Confusion matrix (placeholder)</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-4 gap-1 text-center text-xs">
            {Array.from({ length: 16 }).map((_, i) => (
              <Skeleton key={i} className="h-12 rounded-md bg-slate-100" />
            ))}
          </div>
          <p className="mt-3 text-center text-xs text-slate-400">Awaiting Phase 6 results</p>
        </CardContent>
      </Card>
    </div>
  );
}