"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { ScoreBadge, StatusBadge } from "@/components/shared/status-badges";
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
import { fmtDate, fmtPct, fmtScore } from "@/lib/format";

const PAGE_SIZE = 25;

export default function LeadsPage() {
  const [q, setQ] = useState("");
  const [score, setScore] = useState("");
  const [status, setStatus] = useState("");
  const [source, setSource] = useState("");
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState("created_at");
  const [order, setOrder] = useState<"desc" | "asc">("desc");

  const params = useMemo(
    () => ({
      q: q || undefined,
      score_label: score || undefined,
      status: status || undefined,
      source: source || undefined,
      limit: PAGE_SIZE,
      offset,
      sort,
      order,
    }),
    [q, score, status, source, offset, sort, order],
  );

  const { data, loading, error, reload } = useAsync(() => api.leads(params), [params]);

  const clear = () => {
    setQ("");
    setScore("");
    setStatus("");
    setSource("");
    setOffset(0);
  };

  return (
    <div>
      <PageHeader
        title="All Leads"
        description="Search and filter CRM records from the live database."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => void reload()}>
              Refresh
            </Button>
            <Link
              href="/simulator"
              className="inline-flex h-8 items-center rounded-md bg-indigo-600 px-3 text-sm font-medium text-white hover:bg-indigo-500"
            >
              New lead
            </Link>
          </>
        }
      />

      <div className="mb-3 grid gap-2 rounded-lg border border-slate-200 bg-white p-3 sm:grid-cols-2 lg:grid-cols-5">
        <Input
          placeholder="Search name, email, company"
          value={q}
          onChange={(e) => {
            setOffset(0);
            setQ(e.target.value);
          }}
        />
        <select
          className="h-8 rounded-md border border-slate-200 bg-white px-2 text-sm"
          value={score}
          onChange={(e) => {
            setOffset(0);
            setScore(e.target.value);
          }}
        >
          <option value="">All classifications</option>
          <option value="Hot">Hot</option>
          <option value="Warm">Warm</option>
          <option value="Cold">Cold</option>
        </select>
        <select
          className="h-8 rounded-md border border-slate-200 bg-white px-2 text-sm"
          value={source}
          onChange={(e) => {
            setOffset(0);
            setSource(e.target.value);
          }}
        >
          <option value="">All sources</option>
          <option value="website">Website</option>
          <option value="instagram">Instagram</option>
        </select>
        <Input
          placeholder="Status e.g. SCORED"
          value={status}
          onChange={(e) => {
            setOffset(0);
            setStatus(e.target.value);
          }}
        />
        <div className="flex gap-2">
          <select
            className="h-8 flex-1 rounded-md border border-slate-200 bg-white px-2 text-sm"
            value={`${sort}:${order}`}
            onChange={(e) => {
              const [s, o] = e.target.value.split(":");
              setSort(s);
              setOrder(o as "asc" | "desc");
            }}
          >
            <option value="created_at:desc">Newest</option>
            <option value="created_at:asc">Oldest</option>
            <option value="numerical_score:desc">Score high→low</option>
            <option value="numerical_score:asc">Score low→high</option>
          </select>
          <Button variant="outline" size="sm" onClick={clear}>
            Clear
          </Button>
        </div>
      </div>

      {loading ? <Skeleton className="h-64 w-full" /> : null}
      {error ? <EmptyState title="Failed to load leads" description={error} /> : null}

      {!loading && !error && data ? (
        <>
          {(data.items || []).length === 0 ? (
            <EmptyState title="No leads match" description="Try clearing filters or submit via the simulator." />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Name</TableHead>
                    <TableHead>Company</TableHead>
                    <TableHead>Source</TableHead>
                    <TableHead>Contact</TableHead>
                    <TableHead>Class</TableHead>
                    <TableHead>Score</TableHead>
                    <TableHead>Conf.</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Owner</TableHead>
                    <TableHead>Last interaction</TableHead>
                    <TableHead>Created</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.items.map((l) => (
                    <TableRow key={l.id} className="cursor-pointer hover:bg-slate-50">
                      <TableCell>
                        <Link href={`/leads/${l.id}`} className="font-medium text-indigo-700 hover:underline">
                          {l.customer_name || "Unnamed"}
                        </Link>
                      </TableCell>
                      <TableCell>{l.company || "—"}</TableCell>
                      <TableCell>{l.primary_source}</TableCell>
                      <TableCell className="max-w-[160px] truncate text-xs">
                        {l.email || l.phone || l.instagram_username || "—"}
                      </TableCell>
                      <TableCell>
                        <ScoreBadge label={l.score_label} />
                      </TableCell>
                      <TableCell>{fmtScore(l.numerical_score)}</TableCell>
                      <TableCell>{fmtPct(l.confidence)}</TableCell>
                      <TableCell>
                        <StatusBadge status={l.status} />
                      </TableCell>
                      <TableCell>{l.owner || "—"}</TableCell>
                      <TableCell className="whitespace-nowrap text-xs">{fmtDate(l.last_interaction_at)}</TableCell>
                      <TableCell className="whitespace-nowrap text-xs">{fmtDate(l.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          <div className="mt-3 flex items-center justify-between">
            <div className="text-xs text-slate-500">
              Showing {data.items.length} (offset {offset})
            </div>
            <div className="flex gap-2">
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
                disabled={data.items.length < PAGE_SIZE}
                onClick={() => setOffset((o) => o + PAGE_SIZE)}
              >
                Next
              </Button>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
