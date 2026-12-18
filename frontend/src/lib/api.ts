import type {
  AuditLog,
  Booking,
  CalendarSlot,
  ConversationItem,
  CrmStats,
  ErrorItem,
  Lead,
  MessageItem,
  OutboundAction,
  PublicSettings,
  ReviewItem,
} from "./types";

function resolveApiBase(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) return configured.replace(/\/$/, "");
  if (process.env.NEXT_PUBLIC_USE_API_PROXY === "true") return "/api/backend";
  if (process.env.VERCEL) return "/api/backend";
  return "http://127.0.0.1:8000";
}

const DEFAULT_BASE = resolveApiBase();

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${DEFAULT_BASE}${path}`;
  let res: Response;
  try {
    res = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
      cache: "no-store",
    });
  } catch (err) {
    throw new ApiError(
      err instanceof Error ? err.message : "Network failure — is the backend running?",
      0,
      null,
    );
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail =
      typeof data === "object" && data && "detail" in data
        ? JSON.stringify((data as { detail: unknown }).detail)
        : text || res.statusText;
    throw new ApiError(detail || `HTTP ${res.status}`, res.status, data);
  }
  return data as T;
}

export const api = {
  baseUrl: DEFAULT_BASE,

  health: () =>
    request<{
      status: string;
      phase: number;
      version: string;
      gemini_model: string;
      demo_mode: boolean;
    }>("/health"),

  healthDb: () => request<{ status: string; database: Record<string, unknown> }>("/health/db"),

  stats: () => request<CrmStats>("/api/crm/stats"),

  settings: () => request<PublicSettings>("/api/settings/public"),

  leads: (params: Record<string, string | number | boolean | undefined> = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) q.set(k, String(v));
    });
    const qs = q.toString();
    return request<{ items: Lead[]; limit: number; offset: number }>(
      `/api/leads${qs ? `?${qs}` : ""}`,
    );
  },

  lead: (id: number) => request<Lead>(`/api/leads/${id}`),

  leadActivities: (id: number) =>
    request<{ items: { id: number; activity_type: string; summary: string; created_at: string | null; details?: unknown }[] }>(
      `/api/leads/${id}/activities`,
    ),

  leadScores: (id: number) =>
    request<{ items: Record<string, unknown>[] }>(`/api/leads/${id}/scores`),

  leadMessages: (id: number) =>
    request<{ items: MessageItem[] }>(`/api/leads/${id}/messages`),

  leadConversation: (id: number) =>
    request<{ items: MessageItem[] }>(`/api/leads/${id}/conversation`),

  leadActions: (id: number) =>
    request<{ items: OutboundAction[] }>(`/api/leads/${id}/actions`),

  patchStatus: (id: number, status: string, reason?: string) =>
    request<Lead>(`/api/leads/${id}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status, reason, actor: "dashboard" }),
    }),

  patchOwner: (id: number, owner: string) =>
    request<Lead>(`/api/leads/${id}/owner`, {
      method: "PATCH",
      body: JSON.stringify({ owner, actor: "dashboard" }),
    }),

  rescore: (id: number, explanation?: string) =>
    request<{ lead: Lead; score: Record<string, unknown> }>(`/api/leads/${id}/rescore`, {
      method: "POST",
      body: JSON.stringify({ actor: "dashboard", explanation }),
    }),

  optOut: (id: number) =>
    request<Lead>(`/api/leads/${id}/opt-out`, {
      method: "POST",
      body: JSON.stringify({ reason: "dashboard_opt_out", actor: "dashboard" }),
    }),

  reply: (
    id: number,
    body: { external_event_id: string; body: string; source?: string; use_gemini?: boolean },
  ) =>
    request<Record<string, unknown>>(`/api/leads/${id}/reply`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  executeAction: (id: number, action_type: string, payload: Record<string, unknown> = {}) =>
    request<Record<string, unknown>>(`/api/leads/${id}/execute-action`, {
      method: "POST",
      body: JSON.stringify({ action_type, payload }),
    }),

  feedback: (
    id: number,
    body: {
      feedback_type: string;
      payload?: Record<string, unknown>;
      outcome?: string;
      notes?: string;
    },
  ) =>
    request<Record<string, unknown>>(`/api/leads/${id}/feedback`, {
      method: "POST",
      body: JSON.stringify({ ...body, actor: "dashboard" }),
    }),

  conversations: (limit = 50, offset = 0) =>
    request<{ items: ConversationItem[]; limit: number; offset: number }>(
      `/api/conversations?limit=${limit}&offset=${offset}`,
    ),

  bookings: (leadId?: number) => {
    const q = leadId ? `?lead_id=${leadId}` : "";
    return request<{ items: Booking[] }>(`/api/bookings${q}`);
  },

  booking: (id: number) => request<Booking>(`/api/bookings/${id}`),

  cancelBooking: (id: number) =>
    request<Record<string, unknown>>(`/api/bookings/${id}/cancel`, { method: "POST", body: "{}" }),

  rescheduleBooking: (id: number) =>
    request<Record<string, unknown>>(`/api/bookings/${id}/reschedule`, {
      method: "POST",
      body: JSON.stringify({ actor: "dashboard" }),
    }),

  availability: (limit = 10) =>
    request<{ items: CalendarSlot[] }>(`/api/calendar/availability?limit=${limit}`),

  reviews: (status: string | null = "open") => {
    const q = status === null ? "" : `?status=${encodeURIComponent(status)}`;
    return request<{ items: ReviewItem[] }>(`/api/reviews${q}`);
  },

  acceptReview: (id: number, assigned_owner: string, notes?: string) =>
    request<Record<string, unknown>>(`/api/reviews/${id}/accept`, {
      method: "POST",
      body: JSON.stringify({ assigned_owner, notes, actor: "dashboard" }),
    }),

  resolveReview: (
    id: number,
    body: {
      status: string;
      resolution_notes?: string;
      assigned_owner?: string;
      corrected_score_label?: string;
      corrected_numerical_score?: number;
    },
  ) =>
    request<Record<string, unknown>>(`/api/reviews/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ ...body, actor: "dashboard" }),
    }),

  errors: (status?: string) => {
    const q = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<{ items: ErrorItem[] }>(`/api/errors${q}`);
  },

  retryError: (id: number) =>
    request<Record<string, unknown>>(`/api/errors/${id}/retry`, { method: "POST", body: "{}" }),

  actions: (params: { status?: string; lead_id?: number } = {}) => {
    const q = new URLSearchParams();
    if (params.status) q.set("status", params.status);
    if (params.lead_id) q.set("lead_id", String(params.lead_id));
    const qs = q.toString();
    return request<{ items: OutboundAction[] }>(`/api/actions${qs ? `?${qs}` : ""}`);
  },

  retryAction: (id: number) =>
    request<Record<string, unknown>>(`/api/actions/${id}/retry`, { method: "POST", body: "{}" }),

  processPending: () =>
    request<Record<string, unknown>>(`/api/actions/process-pending`, {
      method: "POST",
      body: "{}",
    }),

  auditLogs: (limit = 50, offset = 0) =>
    request<{ items: AuditLog[]; limit?: number; offset?: number }>(
      `/api/audit-logs?limit=${limit}&offset=${offset}`,
    ),

  webhookWebsite: (payload: Record<string, unknown>, qualify = true) =>
    request<Record<string, unknown>>(`/api/webhooks/website?qualify=${qualify}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  webhookInstagram: (payload: Record<string, unknown>, qualify = true) =>
    request<Record<string, unknown>>(`/api/webhooks/instagram?qualify=${qualify}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  evaluationLatest: (variant?: "v1" | "v2") => {
    const q = variant ? `?variant=${variant}` : "";
    return request<{
      available: boolean;
      message?: string;
      benchmark_version?: string;
      generated_at?: string;
      model?: string;
      partial?: boolean;
      dataset_size?: number;
      category_counts?: Record<string, number>;
      dataset_sha256?: string;
      selected_variant?: string;
      variant?: Record<string, unknown>;
      v1?: Record<string, unknown>;
      v2?: Record<string, unknown> | null;
      comparison?: Record<string, unknown>;
      failures?: unknown[];
    }>(`/api/evaluation/latest${q}`);
  },
};
