export type Role = "member" | "treasurer";
export type DecisionLabel = "approve" | "reject" | "needs_info";
export type Status = "processing" | "ready" | "needs_review" | "approved" | "rejected" | "needs_info" | "paid";

export interface Me {
  id: number;
  email: string;
  name: string | null;
  role: Role;
  org_id: number | null;
  org?: { id: number; name: string; invite_code?: string };
}

export interface RequestSummary {
  id: number;
  purpose: string;
  event: string | null;
  amount_claimed: number;
  attendees: number | null;
  status: Status;
  category: string | null;
  created_at: string;
  decided_at: string | null;
  member: { id: number; name: string | null; email: string };
  vendor: string | null;
  receipt_total: number | null;
  receipt_date: string | null;
  recommendation: DecisionLabel | null;
  guardrail_applied: boolean;
  failed_checks: number;
}

export interface LineItem {
  description: string;
  quantity?: number | null;
  unit_price?: number | null;
  amount: number;
  item_type: string;
}

export interface ReceiptFields {
  vendor: string | null;
  date: string | null;
  receipt_number: string | null;
  subtotal: number | null;
  tax: number | null;
  tip: number | null;
  total: number | null;
  currency: string | null;
  payment_method: string | null;
  line_items: LineItem[];
}

export interface Check {
  id: string;
  name: string;
  source: string;
  status: "pass" | "fail" | "skip";
  detail: string;
  action_if_failed: "reject" | "needs_info";
}

export interface AgentRun {
  id: number;
  model: string;
  prompt_version: string;
  agent_decision: DecisionLabel | null;
  decision: DecisionLabel | null;
  guardrail_applied: boolean;
  guardrail_note: string | null;
  category: string | null;
  confidence: string | null;
  reasons: { point: string; source: string; evidence: string }[];
  tool_calls: { name: string; args: Record<string, unknown>; result?: unknown; latency_ms?: number }[];
  checks: Check[];
  reply_draft: string | null;
  error: string | null;
  cost_usd: number;
  latency_ms: number;
}

export interface DecisionRecord {
  id: number;
  final_decision: DecisionLabel;
  agent_decision: DecisionLabel | null;
  agreed_with_agent: boolean | null;
  category: string | null;
  approved_amount: number | null;
  reply_text: string | null;
  reply_edited: boolean;
  note: string | null;
  decided_at: string;
}

export interface RequestDetail extends RequestSummary {
  preapproval_ref: string | null;
  file_name: string | null;
  file_mime: string | null;
  receipt_url: string | null;
  extraction?: {
    model: string;
    fields: ReceiptFields | null;
    valid: boolean;
    attempts: number;
    error: string | null;
    cost_usd: number;
    latency_ms: number;
  } | null;
  agent_run?: AgentRun | null;
  decisions?: DecisionRecord[];
  reply?: string | null;
}

export interface BudgetStatus {
  category: string;
  allocated: number;
  spent: number;
  pending_other_requests: number;
  remaining: number;
}

export interface Rule {
  id?: number;
  rule_type: string;
  params: Record<string, unknown>;
  enabled: boolean;
}

export interface Metrics {
  requests_total: number;
  by_status: Record<string, number>;
  decided: number;
  agreement_rate: number | null;
  reply_edit_rate: number | null;
  median_review_seconds: number | null;
  median_hours_to_reply: number | null;
  violations_flagged: number;
  guardrail_interventions: number;
  agent_failures: number;
  avg_cost_usd: number | null;
  median_agent_latency_ms: number | null;
}
