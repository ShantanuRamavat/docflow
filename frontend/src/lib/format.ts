export const money = (n: number | null | undefined) =>
  n === null || n === undefined ? "—" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });

export const date = (s: string | null | undefined) =>
  s ? new Date(s.length === 10 ? `${s}T12:00:00` : s).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "—";

export const pct = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `${Math.round(n * 100)}%`);

export const DECISION_LABEL: Record<string, string> = {
  approve: "Approve",
  reject: "Reject",
  needs_info: "Needs info",
};

export const STATUS_LABEL: Record<string, string> = {
  processing: "Processing",
  ready: "Ready for review",
  needs_review: "Needs manual review",
  approved: "Approved",
  rejected: "Rejected",
  needs_info: "More info needed",
  paid: "Paid",
};
