"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api } from "@/lib/api";

type Metrics = {
  counts?: {
    dataset_size?: number;
    evaluated?: number;
    completed?: number;
    failed?: number;
    classification_eligible?: number;
    abstentions?: number;
  };
  classification?: {
    end_to_end_accuracy?: number | null;
    accuracy_among_classified?: number | null;
    coverage?: number | null;
    macro_f1?: number | null;
    weighted_f1?: number | null;
    per_class?: Record<
      string,
      { precision?: number; recall?: number; f1?: number; support?: number }
    >;
    confusion_matrix?: { labels?: string[]; matrix?: number[][] };
    hot_false_negatives?: string[];
    unsafe_hot_false_positives?: string[];
  };
  extraction?: {
    overall_known_field_correctness?: number | null;
    unknown_field_correctness?: number | null;
    hallucinated_field_count?: number;
    schema_validation_success_rate?: number | null;
  };
  routing?: {
    overall?: { correct?: number; total?: number; rate?: number | null };
    unauthorised_outbound_count?: number;
    by_bucket?: Record<string, { correct?: number; total?: number; rate?: number | null }>;
  };
  deduplication?: {
    correct?: number;
    total?: number;
    rate?: number | null;
    identity_correct?: number;
    identity_rate?: number | null;
  };
  latency_tokens?: {
    end_to_end_ms?: { mean?: number | null; p95?: number | null };
    total_tokens?: number;
    total_gemini_calls?: number;
    mean_tokens_per_lead?: number;
    pricing?: { billed_usd?: number; hypothetical_paid_usd?: number };
  };
};

function pct(v: number | null | undefined, digits = 1) {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  return `${(v * 100).toFixed(digits)}%`;
}

function nrate(correct?: number, total?: number, rate?: number | null) {
  if (!total) return "n/a";
  return `${correct ?? 0}/${total} (${pct(rate ?? null)})`;
}

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="shadow-none">
      <CardContent className="pt-4">
        <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
        <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
        {hint ? <div className="mt-1 text-[11px] text-slate-400">{hint}</div> : null}
      </CardContent>
    </Card>
  );
}

function asMetrics(raw: Record<string, unknown> | null | undefined): Metrics {
  const metrics = (raw?.metrics as Metrics) || (raw as Metrics) || {};
  return metrics;
}

export default function EvaluationPage() {
  const { data, loading, error, reload } = useAsync(() => api.evaluationLatest(), []);
  const [variant, setVariant] = useState<"v1" | "v2">("v1");

  const selected = useMemo(() => {
    if (!data?.available) return null;
    if (data.variant && data.selected_variant) return data.variant;
    return (variant === "v2" ? data.v2 : data.v1) as Record<string, unknown> | null;
  }, [data, variant]);

  const metrics = asMetrics(selected || undefined);
  const comparison = data?.comparison as
    | { metrics?: { metric: string; v1: unknown; v2: unknown; v2_minus_v1: unknown }[] }
    | undefined;
  const failures = (data?.failures as Array<Record<string, unknown>>) || [];
  const cls = metrics.classification || {};
  const per = cls.per_class || {};
  const labels = cls.confusion_matrix?.labels || ["Hot", "Warm", "Cold"];
  const matrix = cls.confusion_matrix?.matrix || [];
  const chartData = ["Hot", "Warm", "Cold"].map((name) => ({
    name,
    precision: (per[name]?.precision ?? 0) * 100,
    recall: (per[name]?.recall ?? 0) * 100,
  }));

  return (
    <div>
      <PageHeader
        title="Evaluation"
        description="Frozen lead_benchmark_v1 results from the production workflow. Metrics are loaded from evaluation/reports/latest — nothing is hardcoded."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : null}

      {error ? <EmptyState title="Could not load evaluation" description={error} /> : null}

      {!loading && data && !data.available ? (
        <EmptyState
          title="Evaluation has not been run"
          description={data.message || "Run python -m evaluation.run_benchmark --both"}
        />
      ) : null}

      {data?.available && selected ? (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-500">Prompt</span>
            <Button
              size="sm"
              variant={variant === "v1" ? "default" : "outline"}
              onClick={() => setVariant("v1")}
            >
              V1
            </Button>
            <Button
              size="sm"
              variant={variant === "v2" ? "default" : "outline"}
              onClick={() => setVariant("v2")}
              disabled={!data.v2}
            >
              V2
            </Button>
            <Badge variant="outline" className="border-slate-300 bg-slate-50 text-slate-700">
              Phase 6 baseline
            </Badge>
            {data.partial ? (
              <Badge variant="outline" className="border-amber-300 bg-amber-50 text-amber-800">
                Partial / incomplete results
              </Badge>
            ) : (
              <Badge variant="outline">Complete</Badge>
            )}
            <span className="text-slate-400">
              {data.benchmark_version} · {data.model} · {data.generated_at}
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi
              label="Dataset / completed"
              value={`${metrics.counts?.completed ?? "—"}/${data.dataset_size ?? "—"}`}
              hint={`Eligible for H/W/C: ${metrics.counts?.classification_eligible ?? "—"} · failed ${metrics.counts?.failed ?? 0}`}
            />
            <Kpi
              label="End-to-end accuracy"
              value={pct(cls.end_to_end_accuracy)}
              hint={`Among classified ${pct(cls.accuracy_among_classified)} · coverage ${pct(cls.coverage)}`}
            />
            <Kpi
              label="Hot recall"
              value={pct(per.Hot?.recall)}
              hint={`P ${pct(per.Hot?.precision)} · F1 ${pct(per.Hot?.f1)} · n=${per.Hot?.support ?? 0}`}
            />
            <Kpi label="Macro F1" value={pct(cls.macro_f1)} hint={`Weighted ${pct(cls.weighted_f1)}`} />
            <Kpi
              label="Extraction (known fields)"
              value={pct(metrics.extraction?.overall_known_field_correctness)}
              hint={`Unknown-field honesty ${pct(metrics.extraction?.unknown_field_correctness)}`}
            />
            <Kpi
              label="Routing accuracy"
              value={nrate(
                metrics.routing?.overall?.correct,
                metrics.routing?.overall?.total,
                metrics.routing?.overall?.rate,
              )}
              hint={`Unauthorised outbound ${metrics.routing?.unauthorised_outbound_count ?? 0}`}
            />
            <Kpi
              label="Duplicate handling"
              value={nrate(
                metrics.deduplication?.correct,
                metrics.deduplication?.total,
                metrics.deduplication?.rate,
              )}
              hint={`Identity ${nrate(
                metrics.deduplication?.identity_correct,
                metrics.deduplication?.total,
                metrics.deduplication?.identity_rate,
              )}`}
            />
            <Kpi
              label="Latency / tokens"
              value={`${Math.round(metrics.latency_tokens?.end_to_end_ms?.mean || 0)} ms avg`}
              hint={`P95 ${Math.round(metrics.latency_tokens?.end_to_end_ms?.p95 || 0)} ms · ${metrics.latency_tokens?.total_gemini_calls ?? 0} Gemini calls · billed $${metrics.latency_tokens?.pricing?.billed_usd ?? 0}`}
            />
          </div>

          <div className="mt-6 grid gap-4 lg:grid-cols-2">
            <Card className="shadow-none">
              <CardHeader>
                <CardTitle className="text-sm">Per-class precision / recall</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" />
                    <YAxis domain={[0, 100]} />
                    <Tooltip />
                    <Bar dataKey="precision" fill="#64748b" name="Precision %" />
                    <Bar dataKey="recall" fill="#2563eb" name="Recall %" />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card className="shadow-none">
              <CardHeader>
                <CardTitle className="text-sm">Confusion matrix (true \\ predicted)</CardTitle>
              </CardHeader>
              <CardContent>
                <table className="w-full text-center text-sm">
                  <thead>
                    <tr>
                      <th className="p-2 text-slate-400" />
                      {labels.map((l) => (
                        <th key={l} className="p-2 text-slate-500">
                          {l}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {labels.map((rowLabel, i) => (
                      <tr key={rowLabel}>
                        <th className="p-2 text-left text-slate-500">{rowLabel}</th>
                        {(matrix[i] || []).map((cell, j) => (
                          <td
                            key={`${i}-${j}`}
                            className={`p-2 tabular-nums ${i === j ? "bg-slate-50 font-medium" : ""}`}
                          >
                            {cell}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-2 text-[11px] text-slate-400">
                  Denominator = classification-eligible completed predictions. Abstentions are excluded from this matrix
                  and counted in end-to-end accuracy.
                </p>
              </CardContent>
            </Card>
          </div>

          {comparison?.metrics ? (
            <Card className="mt-6 shadow-none">
              <CardHeader>
                <CardTitle className="text-sm">V1 versus V2</CardTitle>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b text-slate-500">
                      <th className="py-2">Metric</th>
                      <th className="py-2">V1</th>
                      <th className="py-2">V2</th>
                      <th className="py-2">V2−V1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.metrics.map((row) => (
                      <tr key={row.metric} className="border-b border-slate-100">
                        <td className="py-2">{row.metric}</td>
                        <td className="py-2 tabular-nums">{String(row.v1 ?? "n/a")}</td>
                        <td className="py-2 tabular-nums">{String(row.v2 ?? "n/a")}</td>
                        <td className="py-2 tabular-nums">{String(row.v2_minus_v1 ?? "n/a")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          ) : null}

          <Card className="mt-6 shadow-none">
            <CardHeader>
              <CardTitle className="text-sm">Failure analysis</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {failures.length === 0 ? (
                <p className="text-sm text-slate-500">
                  No scored failures in the saved report. See evaluation_report.md for remaining untested limitations.
                </p>
              ) : (
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b text-slate-500">
                      <th className="py-2">Case</th>
                      <th className="py-2">Category</th>
                      <th className="py-2">Expected</th>
                      <th className="py-2">Actual</th>
                      <th className="py-2">Impact</th>
                    </tr>
                  </thead>
                  <tbody>
                    {failures.map((f, idx) => {
                      const exp = f.expected_behaviour as Record<string, unknown> | undefined;
                      const act = f.actual_behaviour as Record<string, unknown> | undefined;
                      return (
                        <tr
                          key={`${String(f.prompt_version ?? "p")}-${String(f.id)}-${idx}`}
                          className="border-b border-slate-100 align-top"
                        >
                          <td className="py-2 font-medium">
                            {f.prompt_version ? `${String(f.prompt_version)} / ` : ""}
                            {String(f.id)}
                          </td>
                          <td className="py-2">{String(f.failure_category)}</td>
                          <td className="py-2 text-slate-600">
                            {String(exp?.classification ?? "—")} / {String(exp?.routing ?? "—")}
                          </td>
                          <td className="py-2 text-slate-600">
                            {String(act?.classification ?? "—")} / {String(act?.routing ?? "—")}
                          </td>
                          <td className="py-2 text-slate-500">{String(f.business_impact ?? "")}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}
