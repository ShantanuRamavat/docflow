"use client";

import AppShell from "@/components/AppShell";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { backendUrl, useApi } from "@/lib/api";
import { money, pct } from "@/lib/format";
import type { BudgetStatus, Metrics } from "@/lib/types";

export default function Dashboard() {
  return (
    <AppShell treasurerOnly>
      <Body />
    </AppShell>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

function Body() {
  const { data: budgets, error: e1 } = useApi<BudgetStatus[]>("/org/budgets");
  const { data: m, error: e2 } = useApi<Metrics>("/org/metrics");
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Budget & metrics</h1>
        <a href={backendUrl("/export.csv")} className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-50">
          Export approved requests (CSV)
        </a>
      </div>
      <ErrorNote error={e1 ?? e2} />
      <Card title="Budget remaining by category">
        {!budgets ? <Spinner /> : budgets.length === 0 ? <p className="text-sm text-slate-500">No categories yet. Add them in Org setup.</p> : (
          <ul className="space-y-4">
            {budgets.map((b) => {
              const used = b.allocated ? Math.min(1, b.spent / b.allocated) : 0;
              const pending = b.allocated ? Math.min(1 - used, b.pending_other_requests / b.allocated) : 0;
              return (
                <li key={b.category}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="font-medium">{b.category}</span>
                    <span className="tabular-nums text-slate-600">
                      <b className={b.remaining < 0 ? "text-rose-700" : "text-slate-900"}>{money(b.remaining)}</b> left of {money(b.allocated)}
                    </span>
                  </div>
                  <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100">
                    <div className="bg-indigo-600" style={{ width: `${used * 100}%` }} />
                    <div className="bg-indigo-200" style={{ width: `${pending * 100}%` }} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{money(b.spent)} spent · {money(b.pending_other_requests)} awaiting review</p>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
      {!m ? <Spinner /> : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Requests processed" value={String(m.requests_total)} hint={`${m.decided} decided`} />
            <Stat label="You agreed with the agent" value={pct(m.agreement_rate)} hint="first decision per request" />
            <Stat label="Replies edited" value={pct(m.reply_edit_rate)} />
            <Stat label="Median review time" value={m.median_review_seconds === null ? "—" : `${Math.round(m.median_review_seconds)}s`} hint="time on the review screen" />
            <Stat label="Median time to reply" value={m.median_hours_to_reply === null ? "—" : `${m.median_hours_to_reply.toFixed(1)}h`} hint="submission to decision" />
            <Stat label="Requests with a failed check" value={String(m.violations_flagged)} />
            <Stat label="Approvals blocked by guardrail" value={String(m.guardrail_interventions)} />
            <Stat label="Avg AI cost per request" value={m.avg_cost_usd === null ? "—" : `$${m.avg_cost_usd.toFixed(4)}`}
              hint={m.median_agent_latency_ms ? `agent p50 ${(m.median_agent_latency_ms / 1000).toFixed(1)}s` : undefined} />
          </div>
          <Card title="By status">
            <div className="flex flex-wrap gap-4 text-sm">
              {Object.entries(m.by_status).map(([k, v]) => <span key={k}><b>{v}</b> {k.replace("_", " ")}</span>)}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
