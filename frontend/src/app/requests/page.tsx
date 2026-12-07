"use client";

import Link from "next/link";

import AppShell from "@/components/AppShell";
import { Card, ErrorNote, Spinner, StatusBadge } from "@/components/ui";
import { useApi } from "@/lib/api";
import { date, money } from "@/lib/format";
import type { RequestSummary } from "@/lib/types";

export default function MyRequests() {
  return (
    <AppShell>
      <List />
    </AppShell>
  );
}

function List() {
  const { data, error } = useApi<RequestSummary[]>("/requests?mine=true", (d) => d.some((r) => r.status === "processing"));
  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">My requests</h1>
        <Link href="/submit" className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">New request</Link>
      </div>
      <ErrorNote error={error} />
      {!data ? <Spinner /> : data.length === 0 ? (
        <Card><p className="text-sm text-slate-600">No requests yet.</p></Card>
      ) : (
        <Card className="p-0">
          <ul className="divide-y divide-slate-100">
            {data.map((r) => (
              <li key={r.id}>
                <Link href={`/requests/${r.id}`} className="flex flex-wrap items-center gap-4 px-5 py-4 hover:bg-slate-50">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-slate-900">{r.purpose}</p>
                    <p className="text-sm text-slate-500">#{r.id} · {r.vendor ?? "Receipt"} · submitted {date(r.created_at)}</p>
                  </div>
                  <span className="font-medium tabular-nums">{money(r.amount_claimed)}</span>
                  <StatusBadge status={r.status} />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
