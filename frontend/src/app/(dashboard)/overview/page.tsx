"use client";

import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { ScoreBadge, StatusBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";

const PIE_COLORS = ["#dc2626", "#d97706", "#2563eb", "#64748b"];

function Kpi({
  label,
  value,
  hint,
}: {
  label: string;
  value: number | string;
  hint?: string;
}) {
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

export default function OverviewPage() {
  const { data, loading, error, reload } = useAsync(() => api.stats(), []);

  if (loading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 8 }).map((_, i) => (
          <Skeleton key={i} className="h-24 rounded-xl" />
        ))}
      </div>
    );
  }

  if (error || !data) {
    return (
      <EmptyState
        title="Could not load overview"
        description={error || "Unknown error"}
      />
    );
  }

  const classData = [
    { name: "Hot", value: data.hot_leads },
    { name: "Warm", value: data.warm_leads },
    { name: "Cold", value: data.cold_leads },
  ].filter((d) => d.value > 0);

  const sourceData = Object.entries(data.by_source || {}).map(([name, value]) => ({
    name,
    value,
  }));

  const funnelData = Object.entries(data.funnel || {})
    .filter(([, v]) => v > 0)
    .map(([name, value]) => ({ name, value }));

  const actionData = Object.entries(data.action_outcomes || {}).map(([name, value]) => ({
    name,
    value,
  }));

  return (
    <div>
      <PageHeader
        title="Overview"
        description="Live KPIs from the LeadPilot database. Percentage deltas are hidden until historical baselines exist."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Total leads" value={data.leads_total} />
        <Kpi label="Hot leads" value={data.hot_leads} />
        <Kpi label="Warm leads" value={data.warm_leads} />
        <Kpi label="Cold leads" value={data.cold_leads} />
        <Kpi label="Meetings booked" value={data.meetings_booked} hint="Simulated bookings" />
        <Kpi label="Pending reviews" value={data.open_reviews} />
        <Kpi label="Messages delivered" value={data.messages_delivered} hint="Simulated outbound" />
        <Kpi
          label="Failed / pending actions"
          value={data.actions_failed + data.actions_pending}
          hint={`${data.actions_failed} failed · ${data.actions_pending} pending`}
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Classification distribution</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            {classData.length === 0 ? (
              <EmptyState title="No scored leads yet" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={classData} dataKey="value" nameKey="name" outerRadius={90} label>
                    {classData.map((_, i) => (
                      <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Leads by source</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            {sourceData.length === 0 ? (
              <EmptyState title="No source data yet" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sourceData}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="name" fontSize={12} />
                  <YAxis allowDecimals={false} fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Lead activity (14 days)</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.activity_by_day || []}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" hide />
                <YAxis allowDecimals={false} fontSize={12} />
                <Tooltip />
                <Bar dataKey="count" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Lifecycle funnel</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            {funnelData.length === 0 ? (
              <EmptyState title="No funnel activity yet" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={funnelData} layout="vertical" margin={{ left: 24 }}>
                  <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                  <XAxis type="number" allowDecimals={false} fontSize={12} />
                  <YAxis type="category" dataKey="name" width={110} fontSize={10} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#6366f1" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-sm">Automated action outcomes</CardTitle>
          </CardHeader>
          <CardContent className="h-56">
            {actionData.length === 0 ? (
              <EmptyState title="No actions recorded yet" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={actionData}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="name" fontSize={12} />
                  <YAxis allowDecimals={false} fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle className="text-sm">Recent leads</CardTitle>
            <Link href="/leads" className="text-sm text-indigo-600 hover:underline">
              View all
            </Link>
          </CardHeader>
          <CardContent className="space-y-2">
            {(data.recent_leads || []).length === 0 ? (
              <EmptyState title="No leads yet" description="Use Lead Simulator to capture one." />
            ) : (
              data.recent_leads.map((l) => (
                <Link
                  key={l.id}
                  href={`/leads/${l.id}`}
                  className="flex items-center justify-between rounded-md border border-slate-100 px-3 py-2 text-sm hover:bg-slate-50"
                >
                  <div>
                    <div className="font-medium">{l.customer_name || "Unnamed"}</div>
                    <div className="text-xs text-slate-500">
                      {l.company || "—"} · {l.primary_source}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <ScoreBadge label={l.score_label} />
                    <StatusBadge status={l.status} />
                  </div>
                </Link>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader>
            <CardTitle className="text-sm">Recent activity</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {(data.recent_activities || []).length === 0 ? (
              <EmptyState title="No activity yet" />
            ) : (
              data.recent_activities.map((a) => (
                <div key={a.id} className="rounded-md border border-slate-100 px-3 py-2 text-sm">
                  <div className="font-medium">{a.summary}</div>
                  <div className="text-xs text-slate-500">
                    Lead #{a.lead_id} · {a.activity_type} · {fmtDate(a.created_at)}
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <Link
          href="/simulator"
          className="inline-flex h-8 items-center rounded-md bg-indigo-600 px-3 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Open Lead Simulator
        </Link>
        <Link
          href="/reviews"
          className="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium hover:bg-slate-50"
        >
          Human review
        </Link>
        <Link
          href="/errors"
          className="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-sm font-medium hover:bg-slate-50"
        >
          Error queue
        </Link>
      </div>
    </div>
  );
}
