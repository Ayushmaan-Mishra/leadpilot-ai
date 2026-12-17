"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { ScoreBadge, StatusBadge } from "@/components/shared/status-badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { api, ApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { ConversationItem, MessageItem } from "@/lib/types";

function deliveryFromMeta(meta: Record<string, unknown> | null | undefined): string | null {
  if (!meta) return null;
  const ds = meta.delivery_status;
  return typeof ds === "string" ? ds : null;
}

export default function ConversationsPage() {
  const { data, loading, error, reload } = useAsync(() => api.conversations(80, 0), []);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [replyBody, setReplyBody] = useState("");
  const [useGemini, setUseGemini] = useState(false);
  const [sending, setSending] = useState(false);

  const items = useMemo(() => data?.items || [], [data?.items]);
  const activeId = selectedId ?? items[0]?.lead_id ?? null;
  const selected: ConversationItem | undefined = items.find((c) => c.lead_id === activeId);

  const {
    data: msgData,
    loading: msgLoading,
    reload: reloadMsgs,
  } = useAsync(
    () => (activeId ? api.leadConversation(activeId) : Promise.resolve({ items: [] as MessageItem[] })),
    [activeId],
  )

  const messages = msgData?.items || [];

  const sendReply = async () => {
    if (!activeId || !replyBody.trim()) return;
    if (selected?.opted_out) {
      toast.error("Lead has opted out — replies are disabled.");
      return;
    }
    setSending(true);
    try {
      const external_event_id =
        typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `sim-${Date.now()}`;
      await api.reply(activeId, {
        external_event_id,
        body: replyBody.trim(),
        source: "dashboard_simulator",
        use_gemini: useGemini,
      });
      toast.success("Reply submitted");
      setReplyBody("");
      void reloadMsgs();
      void reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Reply failed");
    } finally {
      setSending(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Conversations"
        description="Thread list and message history. Customer replies below are synthetic demo inputs only."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh list
          </Button>
        }
      />

      {loading ? <Skeleton className="h-96 w-full" /> : null}
      {error ? <EmptyState title="Failed to load conversations" description={error} /> : null}

      {!loading && !error ? (
        <div className="grid min-h-[520px] gap-0 overflow-hidden rounded-lg border border-slate-200 bg-white lg:grid-cols-[minmax(240px,320px)_1fr]">
          <div>
            <div className="border-b border-slate-200 px-3 py-2 text-xs font-medium text-slate-500">
              Threads ({items.length})
            </div>
            <div className="max-h-[calc(100vh-200px)] overflow-y-auto">
              {items.length === 0 ? (
                <EmptyState title="No conversations" description="Messages appear after inbound or outbound activity." />
              ) : (
                items.map((c) => (
                  <button
                    key={c.lead_id}
                    type="button"
                    onClick={() => setSelectedId(c.lead_id)}
                    className={`w-full border-b border-slate-100 px-3 py-3 text-left text-sm hover:bg-slate-50 ${
                      activeId === c.lead_id ? "bg-indigo-50/80" : ""
                    }`}
                  >
                    <div className="font-medium">{c.customer_name || "Unnamed"}</div>
                    <div className="text-xs text-slate-500">{c.company || "—"}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <ScoreBadge label={c.score_label} />
                      <StatusBadge status={c.status} />
                    </div>
                    <div className="mt-1 text-[11px] text-slate-400">
                      {c.primary_source} · {c.message_count} msgs · {fmtDate(c.last_message_at)}
                    </div>
                    {c.last_message_preview ? (
                      <p className="mt-1 line-clamp-2 text-xs text-slate-600">{c.last_message_preview}</p>
                    ) : null}
                  </button>
                ))
              )}
            </div>
          </div>

          <div className="flex flex-col border-l border-slate-200">
            {selected ? (
              <>
                <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-4 py-3">
                  <span className="font-semibold">{selected.customer_name || "Unnamed"}</span>
                  <ScoreBadge label={selected.score_label} />
                  <StatusBadge status={selected.status} />
                  <Badge variant="outline" className="text-xs">
                    {selected.primary_source}
                  </Badge>
                  {selected.opted_out ? (
                    <Badge variant="outline" className="border-red-200 bg-red-50 text-red-700">
                      Opted out
                    </Badge>
                  ) : null}
                  <Link
                    href={`/leads/${selected.lead_id}`}
                    className="ml-auto text-sm text-indigo-600 hover:underline"
                  >
                    Open lead
                  </Link>
                </div>

                <div className="flex-1 space-y-3 overflow-y-auto p-4">
                  {msgLoading ? <Skeleton className="h-48 w-full" /> : null}
                  {!msgLoading && messages.length === 0 ? (
                    <EmptyState title="No messages yet" />
                  ) : (
                    messages.map((m) => {
                      const inbound = m.direction === "inbound";
                      const delivery = deliveryFromMeta(m.metadata);
                      return (
                        <div
                          key={m.id}
                          className={`flex ${inbound ? "justify-start" : "justify-end"}`}
                        >
                          <div
                            className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                              inbound
                                ? "bg-slate-100 text-slate-900"
                                : "bg-indigo-600 text-white"
                            }`}
                          >
                            <p className="whitespace-pre-wrap">{m.body}</p>
                            <div
                              className={`mt-1 flex flex-wrap gap-2 text-[10px] ${
                                inbound ? "text-slate-500" : "text-indigo-200"
                              }`}
                            >
                              <span>{inbound ? "Inbound" : "Outbound"}</span>
                              <span>{fmtDate(m.created_at)}</span>
                              {m.simulated ? <span>simulated</span> : null}
                              {delivery ? <span>delivery: {delivery}</span> : null}
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                <div className="border-t border-slate-200 p-4">
                  <div className="mb-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                    <strong>Simulator warning:</strong> Messages sent here are synthetic customer replies for demo
                    purposes. They are not real SMS, email, or Instagram DMs.
                  </div>
                  <Textarea
                    placeholder={
                      selected.opted_out
                        ? "Replies disabled — lead opted out"
                        : "Type a simulated customer reply…"
                    }
                    value={replyBody}
                    disabled={selected.opted_out}
                    onChange={(e) => setReplyBody(e.target.value)}
                    rows={3}
                    className="mb-2"
                  />
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
                      <input
                        type="checkbox"
                        checked={useGemini}
                        onChange={(e) => setUseGemini(e.target.checked)}
                        disabled={selected.opted_out}
                      />
                      Use Gemini for reply handling (default off to preserve quota)
                    </label>
                    <Button
                      size="sm"
                      className="bg-indigo-600 hover:bg-indigo-500"
                      disabled={sending || selected.opted_out || !replyBody.trim()}
                      onClick={() => void sendReply()}
                    >
                      {sending ? "Sending…" : "Send simulated reply"}
                    </Button>
                  </div>
                </div>
              </>
            ) : (
              <EmptyState title="Select a conversation" />
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}