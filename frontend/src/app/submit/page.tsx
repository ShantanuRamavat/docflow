"use client";

import Link from "next/link";
import { useState } from "react";

import AppShell from "@/components/AppShell";
import { Button, Card, ErrorNote, Field, inputClass } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { RequestSummary } from "@/lib/types";
import { prepareReceipt } from "@/lib/upload";

export default function Submit() {
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({ purpose: "", event: "", amount_claimed: "", attendees: "", preapproval_ref: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<RequestSummary | null>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", await prepareReceipt(file));
      for (const [k, v] of Object.entries(form)) if (v.trim()) fd.append(k, v.trim());
      setDone(await api<RequestSummary>("/requests", { method: "POST", body: fd }));
      setForm({ purpose: "", event: "", amount_claimed: "", attendees: "", preapproval_ref: "" });
      setFile(null);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, (err as Error).message));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-2xl">
        <h1 className="mb-1 text-2xl font-semibold">Submit a receipt</h1>
        <p className="mb-6 text-sm text-slate-600">Upload a photo or PDF and tell us what it was for. Your treasurer gets it with the checks already done.</p>
        {done && (
          <div className="mb-4 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
            Request #{done.id} submitted. Track it in <Link href="/requests" className="font-medium underline">My requests</Link>.
          </div>
        )}
        <Card>
          <form className="space-y-4" onSubmit={submit}>
            <Field label="Receipt" hint="A photo (we shrink it for you) or a PDF up to 4 MB.">
              <input type="file" accept="image/*,application/pdf" required
                className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-indigo-50 file:px-3 file:py-2 file:text-indigo-700"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </Field>
            <Field label="What was it for?">
              <textarea className={inputClass} rows={2} required minLength={3} value={form.purpose} onChange={set("purpose")}
                placeholder="Pizza for our general body meeting" />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Event (optional)"><input className={inputClass} value={form.event} onChange={set("event")} placeholder="GBM, Nov 20" /></Field>
              <Field label="Amount to reimburse ($)">
                <input className={inputClass} type="number" step="0.01" min="0.01" required value={form.amount_claimed} onChange={set("amount_claimed")} />
              </Field>
              <Field label="Number of attendees" hint="Needed for food purchases.">
                <input className={inputClass} type="number" min="1" value={form.attendees} onChange={set("attendees")} />
              </Field>
              <Field label="Pre-approval reference (optional)" hint="For large purchases approved in advance.">
                <input className={inputClass} value={form.preapproval_ref} onChange={set("preapproval_ref")} />
              </Field>
            </div>
            <ErrorNote error={error} />
            <Button type="submit" disabled={busy || !file}>{busy ? "Uploading…" : "Submit for reimbursement"}</Button>
          </form>
        </Card>
      </div>
    </AppShell>
  );
}
