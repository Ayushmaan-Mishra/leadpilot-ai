export type Lead = {
  id: number;
  public_id: string;
  primary_source: string;
  sources: string[];
  customer_name: string | null;
  email: string | null;
  phone: string | null;
  instagram_user_id: string | null;
  instagram_username: string | null;
  company: string | null;
  location: string | null;
  original_enquiry: string | null;
  extracted_fields: Record<string, unknown> | null;
  numerical_score: number | null;
  score_label: string | null;
  score_reason: string | null;
  confidence: number | null;
  signals: Record<string, unknown> | null;
  evidence: unknown[] | null;
  status: string;
  owner: string | null;
  routing_decision: string | null;
  opted_out: boolean;
  scoring_unavailable: boolean;
  created_at: string | null;
  updated_at: string | null;
  last_interaction_at: string | null;
};

export type CrmStats = {
  leads_total: number;
  by_status: Record<string, number>;
  by_score_label: Record<string, number>;
  open_reviews: number;
  open_errors: number;
  hot_leads: number;
  warm_leads: number;
  cold_leads: number;
  meetings_booked: number;
  messages_delivered: number;
  actions_completed: number;
  actions_failed: number;
  actions_pending: number;
  actions_suppressed: number;
  by_source: Record<string, number>;
  activity_by_day: { date: string; count: number }[];
  funnel: Record<string, number>;
  action_outcomes: Record<string, number>;
  recent_leads: Lead[];
  recent_activities: {
    id: number;
    lead_id: number;
    activity_type: string;
    summary: string;
    created_at: string | null;
  }[];
};

export type PublicSettings = {
  llm_provider: string;
  gemini_model: string;
  demo_mode: boolean;
  qualification_prompt_version: string;
  scoring_version: string;
  hot_threshold: number;
  warm_threshold: number;
  automation_confidence_threshold: number;
  max_outreach_per_24h: number;
  max_warm_followups_per_24h: number;
  max_transactional_replies_per_24h: number;
  max_clarifying_questions: number;
  clarification_expiry_hours: number;
  consultation_duration_minutes: number;
  business_timezone: string;
  simulated_messaging: boolean;
  simulated_calendar: boolean;
  phase: number;
  app_version: string;
};

export type ConversationItem = {
  lead_id: number;
  customer_name: string | null;
  company: string | null;
  score_label: string | null;
  status: string;
  primary_source: string;
  opted_out: boolean;
  last_message_preview: string | null;
  last_message_at: string | null;
  message_count: number;
};

export type MessageItem = {
  id: number;
  direction: string;
  body: string;
  simulated?: boolean;
  metadata?: Record<string, unknown> | null;
  created_at: string | null;
};

export type Booking = {
  id: number;
  booking_reference: string;
  lead_id: number;
  slot_id: number | null;
  status: string;
  timezone: string;
  starts_at: string | null;
  ends_at: string | null;
  customer_accepted: boolean;
  simulated_meeting_label: string;
  join_link: null;
  note?: string;
};

export type ReviewItem = {
  id: number;
  lead_id: number;
  reason: string;
  priority: string;
  status: string;
  assigned_owner: string | null;
  resolution_notes: string | null;
  resolution_history: unknown;
  correlation_id: string | null;
  created_at: string | null;
};

export type ErrorItem = {
  id: number;
  lead_id: number | null;
  webhook_event_id: number | null;
  failed_stage: string;
  error_category: string;
  error_message: string;
  retry_count: number;
  max_retries: number;
  retry_eligible: boolean;
  next_retry_at: string | null;
  resolution_status: string;
  correlation_id: string | null;
  created_at: string | null;
};

export type AuditLog = {
  id: number;
  correlation_id: string | null;
  lead_id: number | null;
  event_type: string;
  summary: string;
  payload: Record<string, unknown> | null;
  created_at: string | null;
};

export type OutboundAction = {
  id: number;
  lead_id: number;
  action_type: string;
  idempotency_key: string;
  status: string;
  attempt_count: number;
  delivery_reference: string | null;
  failure_reason: string | null;
  suppression_reason: string | null;
  result: Record<string, unknown> | null;
  created_at: string | null;
};

export type CalendarSlot = {
  slot_public_id: string;
  starts_at: string;
  ends_at: string;
  status: string;
  timezone?: string;
};
