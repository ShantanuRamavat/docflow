"use client";

import { useState } from "react";

import { Button, ErrorNote, inputClass } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { LineItem, ReceiptFields, RequestDetail } from "@/lib/types";

const ITEM_TYPES = ["food", "alcohol", "supplies", "travel", "lodging", "equipment", "services", "printing", "gift", "other"];
const EMPTY: ReceiptFields = { vendor: "", date: "", receipt_number: "", subtotal: null, tax: null, tip: null, total: null,
  currency: "USD", payment_method: "", line_items: [] };

const num = (s: string) => (s.trim() === "" ? null : Number(s));

export default function ExtractionEditor({ initial, requestId, onSaved }: {
  initial: ReceiptFields | null; requestId: number; onSaved: (d: RequestDetail) => void;
}) {
  const [f, setF] = useState<ReceiptFields>(initial ?? EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const setItem = (i: number, patch: Partial<LineItem>) =>
    setF({ ...f, line_items: f.line_items.map((li, j) => (j === i ? { ...li, ...patch } : li)) });

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const body = { ...f, vendor: f.vendor || null, date: f.date || null, receipt_number: f.receipt_number || null,
        payment_method: f.payment_method || null };
      onSaved(await api<RequestDetail>(`/requests/${requestId}/extraction`, { method: "PUT", body: JSON.stringify(body) }));
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setBusy(false);
    }
  }

  const text = (k: "vendor" | "date" | "receipt_number" | "payment_method", ph: string) => (
    <input className={inputClass} placeholder={ph} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
  );
  const amount = (k: "subtotal" | "tax" | "tip" | "total") => (
    <input className={inputClass} type="number" step="0.01" placeholder={k} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: num(e.target.value) })} />
  );

  return (
    <div className="space-y-3 text-sm">
      <div className="grid gap-2 sm:grid-cols-4">
        {text("vendor", "Vendor")}{text("date", "YYYY-MM-DD")}{text("receipt_number", "Receipt #")}{text("payment_method", "Payment")}
        {amount("subtotal")}{amount("tax")}{amount("tip")}{amount("total")}
      </div>
      <div className="space-y-2">
        {f.line_items.map((li, i) => (
          <div key={i} className="grid grid-cols-[1fr_8rem_7rem_2rem] gap-2">
            <input className={inputClass} value={li.description} onChange={(e) => setItem(i, { description: e.target.value })} />
            <select className={inputClass} value={li.item_type} onChange={(e) => setItem(i, { item_type: e.target.value })}>
              {ITEM_TYPES.map((t) => <option key={t}>{t}</option>)}
            </select>
            <input className={inputClass} type="number" step="0.01" value={li.amount} onChange={(e) => setItem(i, { amount: Number(e.target.value) })} />
            <button className="text-slate-400 hover:text-rose-600" onClick={() => setF({ ...f, line_items: f.line_items.filter((_, j) => j !== i) })}>✕</button>
          </div>
        ))}
        <Button variant="ghost" onClick={() => setF({ ...f, line_items: [...f.line_items, { description: "", amount: 0, item_type: "other" }] })}>+ Line item</Button>
      </div>
      <ErrorNote error={error} />
      <Button disabled={busy} onClick={save}>{busy ? "Re-checking…" : "Save and re-run checks"}</Button>
    </div>
  );
}
