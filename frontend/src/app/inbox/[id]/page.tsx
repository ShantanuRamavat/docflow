"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import AppShell from "@/components/AppShell";
import ExtractionEditor from "@/components/ExtractionEditor";
import ReceiptViewer from "@/components/ReceiptViewer";
import { Button, Card, DecisionBadge, ErrorNote, Field, inputClass, Spinner, StatusBadge } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { date, DECISION_LABEL, money } from "@/lib/format";
import type { BudgetStatus, Check, DecisionLabel, RequestDetail } from "@/lib/types";

export default function Review() {
  return (
    <AppShell treasurerOnly>
      <ReviewScreen />
    </AppShell>
  );
}

const ICON: Record<Check["status"], string> = { pass: "✓", fail: "✕", skip: "–" };
const ICON_STYLE: Record<Check["status"], string> = {
  pass: "bg-emerald-100 text-emerald-700", fail: "bg-rose-100 text-rose-700", skip: "bg-slate-100 text-slate-500",
};

function ReviewScreen() {
  const { id } = useParams<{ id: string }>();
  const { data: r, error, reload, setData } = useApi<RequestDetail>(`/requests/${id}`, (d) => d.status === "processing");
  const { data: budgets } = useApi<BudgetStatus[]>("/org/budgets");
  const [editing, setEditing] = useState(false);
  if (error) return <ErrorNote error={error} />;
  if (!r) return <Spinner />;

  const run = r.agent_run;
  const ext = r.extraction;
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)]">
      <div className="space-y-4">
        <Link href="/inbox" className="text-sm text-slate-500 hover:text-slate-800">← Inbox</Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold">#{r.id} · {money(r.amount_claimed)}</h1>
          <StatusBadge status={r.status} />
        </div>
        <Card>
          <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-slate-500">Member</dt><dd>{r.member.name} <span className="text-slate-400">{r.member.email}</span></dd>
            <dt className="text-slate-500">Purpose</dt><dd>{r.purpose}</dd>
            <dt className="text-slate-500">Event</dt><dd>{r.event ?? "—"}</dd>
            <dt className="text-slate-500">Attendees</dt><dd>{r.attendees ?? "—"}</dd>
            <dt className="text-slate-500">Pre-approval</dt><dd>{r.preapproval_ref ?? "—"}</dd>
            <dt className="text-slate-500">Submitted</dt><dd>{date(r.created_at)}</dd>
          </dl>
        </Card>

        {r.status === "processing" && <Card><Spinner label="Reading the receipt and running checks…" /></Card>}

        {run && (
          <Card title="Agent recommendation" actions={<DecisionBadge decision={run.decision} />}>
            {run.error && <p className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">No recommendation: {run.error}</p>}
            {run.guardrail_applied && (
              <p className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800"><b>Guardrail:</b> {run.guardrail_note}</p>
            )}
            {run.reasons.length > 0 && (
              <ul className="space-y-2 text-sm">
                {run.reasons.map((x, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="mt-0.5 shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">{x.source}</span>
                    <span><span className="font-medium">{x.point}.</span> <span className="text-slate-600">{x.evidence}</span></span>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-xs text-slate-500">
              Category: <b>{run.category ?? "—"}</b> · confidence {run.confidence ?? "—"} · {run.model} ({run.prompt_version}) ·
              {" "}{(run.latency_ms / 1000).toFixed(1)}s · ${run.cost_usd.toFixed(4)}
            </p>
            {run.tool_calls.length > 0 && (
              <details className="mt-3 text-xs">
                <summary className="cursor-pointer text-slate-500">Tool calls ({run.tool_calls.length})</summary>
                <ol className="mt-2 space-y-2">
                  {run.tool_calls.map((t, i) => (
                    <li key={i} className="rounded bg-slate-50 p-2 font-mono">
                      <div className="font-semibold">{t.name}({JSON.stringify(t.args)})</div>
                      {t.result !== undefined && <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-slate-600">{JSON.stringify(t.result, null, 1)}</pre>}
                    </li>
                  ))}
                </ol>
              </details>
            )}
          </Card>
        )}

        {run && run.checks.length > 0 && (
          <Card title="Rule checks">
            <ul className="space-y-2">
              {run.checks.map((c) => (
                <li key={c.id} className="flex gap-3 text-sm">
                  <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-xs font-bold ${ICON_STYLE[c.status]}`}>{ICON[c.status]}</span>
                  <div>
                    <p className="font-medium">{c.name}{c.status === "fail" && <span className="ml-2 text-xs font-normal text-rose-700">→ {DECISION_LABEL[c.action_if_failed]}</span>}</p>
                    <p className="text-slate-600">{c.detail}</p>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        )}

        {r.status !== "processing" && (
          <DecisionPanel r={r} budgets={budgets ?? []} onDone={reload} />
        )}

        <Card title="Receipt fields" actions={
          r.status !== "processing" && !["approved", "paid"].includes(r.status) &&
          <Button variant="secondary" onClick={() => setEditing(!editing)}>{editing ? "Cancel" : ext?.valid ? "Correct fields" : "Enter fields"}</Button>
        }>
          {ext && !ext.valid && <p className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Could not read this receipt automatically: {ext.error}</p>}
          {editing ? (
            <ExtractionEditor initial={ext?.fields ?? null} requestId={r.id} onSaved={(d) => { setData(d); setEditing(false); }} />
          ) : ext?.fields ? (
            <FieldsTable f={ext.fields} />
          ) : (
            <p className="text-sm text-slate-500">No receipt data.</p>
          )}
          {r.status === "needs_review" && !editing && (
            <Button variant="ghost" className="mt-3" onClick={async () => { await api(`/requests/${r.id}/reprocess`, { method: "POST" }); reload(); }}>
              Retry automatic processing
            </Button>
          )}
        </Card>

        {r.decisions && r.decisions.length > 0 && (
          <Card title="Decision history">
            <ul className="space-y-2 text-sm">
              {r.decisions.map((d) => (
                <li key={d.id} className="flex flex-wrap gap-x-2">
                  <b>{DECISION_LABEL[d.final_decision]}</b>
                  <span className="text-slate-500">{date(d.decided_at)}</span>
                  {d.agreed_with_agent !== null && <span className="text-slate-500">· {d.agreed_with_agent ? "agreed with agent" : "overrode agent"}</span>}
                  {d.reply_edited && <span className="text-slate-500">· reply edited</span>}
                  {d.note && <span className="w-full text-slate-600">Note: {d.note}</span>}
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
      <ReceiptViewer requestId={r.id} mime={r.file_mime} signedUrl={r.receipt_url} />
    </div>
  );
}

function FieldsTable({ f }: { f: NonNullable<NonNullable<RequestDetail["extraction"]>["fields"]> }) {
  return (
    <div className="text-sm">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
        {[["Vendor", f.vendor], ["Date", f.date], ["Receipt #", f.receipt_number], ["Payment", f.payment_method],
          ["Subtotal", money(f.subtotal)], ["Tax", money(f.tax)], ["Tip", money(f.tip)], ["Total", money(f.total)]].map(([k, v]) => (
          <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium">{v ?? "—"}</dd></div>
        ))}
      </dl>
      {f.line_items.length > 0 && (
        <table className="mt-4 w-full">
          <thead className="text-xs text-slate-500"><tr><th className="py-1 text-left">Item</th><th className="text-left">Type</th><th className="text-right">Amount</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {f.line_items.map((li, i) => (
              <tr key={i}>
                <td className="py-1">{li.description}</td>
                <td><span className={`rounded px-1.5 py-0.5 text-xs ${li.item_type === "alcohol" ? "bg-rose-100 text-rose-700" : "bg-slate-100 text-slate-600"}`}>{li.item_type}</span></td>
                <td className="text-right tabular-nums">{money(li.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function DecisionPanel({ r, budgets, onDone }: { r: RequestDetail; budgets: BudgetStatus[]; onDone: () => void }) {
  const run = r.agent_run;
  const started = useRef<number>(0);
  const [category, setCategory] = useState(r.category ?? run?.category ?? "");
  const [amount, setAmount] = useState(String(r.amount_claimed));
  const [reply, setReply] = useState(run?.reply_draft ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  useEffect(() => { started.current = Date.now(); }, []);

  const decided = ["approved", "rejected", "paid"].includes(r.status);
  const budget = budgets.find((b) => b.category === category);

  async function decide(decision: DecisionLabel) {
    setBusy(true);
    setError(null);
    try {
      await api(`/requests/${r.id}/decision`, {
        method: "POST",
        body: JSON.stringify({
          decision, category: category || null, approved_amount: decision === "approve" ? Number(amount) : null,
          reply_text: reply, note: note || null, review_seconds: Math.round((Date.now() - started.current) / 1000),
        }),
      });
      onDone();
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setBusy(false);
    }
  }

  if (r.status === "paid") return null;
  if (r.status === "approved") {
    return (
      <Card title="Payment">
        <p className="mb-3 text-sm text-slate-600">Approved for {money(r.decisions?.[0]?.approved_amount ?? r.amount_claimed)} from {r.category}.</p>
        <Button variant="success" disabled={busy} onClick={async () => { setBusy(true); await api(`/requests/${r.id}/mark-paid`, { method: "POST" }); onDone(); }}>
          Mark as paid
        </Button>
      </Card>
    );
  }
  return (
    <Card title={decided ? "Change decision" : "Your decision"}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Budget category" hint={budget ? `${money(budget.remaining)} remaining of ${money(budget.allocated)}` : undefined}>
          <select className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">—</option>
            {budgets.map((b) => <option key={b.category} value={b.category}>{b.category}</option>)}
          </select>
        </Field>
        <Field label="Amount to reimburse">
          <input className={inputClass} type="number" step="0.01" min="0" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
      </div>
      <div className="mt-4">
        <Field label="Reply to member" hint={run?.reply_draft ? "Drafted by the agent. Edit freely." : undefined}>
          <textarea className={inputClass} rows={4} value={reply} onChange={(e) => setReply(e.target.value)} />
        </Field>
      </div>
      <div className="mt-4">
        <Field label="Internal note (optional)"><input className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
      <ErrorNote error={error} />
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="success" disabled={busy} onClick={() => decide("approve")}>Approve{run?.decision === "approve" ? " (agent)" : ""}</Button>
        <Button variant="warning" disabled={busy} onClick={() => decide("needs_info")}>Ask for info{run?.decision === "needs_info" ? " (agent)" : ""}</Button>
        <Button variant="danger" disabled={busy} onClick={() => decide("reject")}>Reject{run?.decision === "reject" ? " (agent)" : ""}</Button>
      </div>
      <p className="mt-3 text-xs text-slate-500">Sending the reply to the member is up to you: copy it into your usual channel. Members also see it on their request page.</p>
    </Card>
  );
}
