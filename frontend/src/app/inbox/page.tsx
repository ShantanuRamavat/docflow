"use client";

import Link from "next/link";
import { useState } from "react";

import AppShell from "@/components/AppShell";
import { Card, DecisionBadge, ErrorNote, Spinner, StatusBadge } from "@/components/ui";
import { useApi } from "@/lib/api";
import { date, money } from "@/lib/format";
import type { RequestSummary } from "@/lib/types";

const TABS = [
  { key: "ready,needs_review,processing", label: "To review" },
  { key: "needs_info", label: "Waiting on member" },
  { key: "approved", label: "Approved (unpaid)" },
  { key: "paid", label: "Paid" },
  { key: "rejected", label: "Rejected" },
  { key: "", label: "All" },
];

export default function Inbox() {
  return (
    <AppShell treasurerOnly>
      <Queue />
    </AppShell>
  );
}

function Queue() {
  const [tab, setTab] = useState(TABS[0].key);
  const { data, error } = useApi<RequestSummary[]>(`/requests${tab ? `?status=${tab}` : ""}`,
    (d) => d.some((r) => r.status === "processing"));
  return (
    <div>
      <h1 className="mb-4 text-2xl font-semibold">Inbox</h1>
      <div className="mb-4 flex flex-wrap gap-1">
        {TABS.map((t) => (
          <button key={t.label} onClick={() => setTab(t.key)}
            className={`rounded-md px-3 py-1.5 text-sm ${tab === t.key ? "bg-slate-900 text-white" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"}`}>
            {t.label}
          </button>
        ))}
      </div>
      <ErrorNote error={error} />
      {!data ? <Spinner /> : data.length === 0 ? (
        <Card><p className="text-sm text-slate-600">Nothing here. 🎉</p></Card>
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Request</th><th className="px-4 py-3">Member</th><th className="px-4 py-3">Vendor</th>
                <th className="px-4 py-3 text-right">Claimed</th><th className="px-4 py-3">Checks</th>
                <th className="px-4 py-3">Agent</th><th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <Link href={`/inbox/${r.id}`} className="font-medium text-indigo-700 hover:underline">#{r.id} {r.purpose.slice(0, 48)}{r.purpose.length > 48 ? "…" : ""}</Link>
                    <div className="text-xs text-slate-500">{date(r.created_at)}{r.category ? ` · ${r.category}` : ""}</div>
                  </td>
                  <td className="px-4 py-3">{r.member.name ?? r.member.email}</td>
                  <td className="px-4 py-3">{r.vendor ?? "—"}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{money(r.amount_claimed)}</td>
                  <td className="px-4 py-3">
                    {r.status === "processing" ? "…" : r.failed_checks ? <span className="text-rose-700">{r.failed_checks} failed</span> : <span className="text-emerald-700">all pass</span>}
                  </td>
                  <td className="px-4 py-3"><DecisionBadge decision={r.recommendation} /></td>
                  <td className="px-4 py-3"><StatusBadge status={r.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
