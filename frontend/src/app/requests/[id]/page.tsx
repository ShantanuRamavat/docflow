"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import AppShell from "@/components/AppShell";
import ReceiptViewer from "@/components/ReceiptViewer";
import { Button, Card, ErrorNote, Spinner, StatusBadge } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { date, money } from "@/lib/format";
import type { RequestDetail } from "@/lib/types";

export default function MyRequest() {
  return (
    <AppShell>
      <Detail />
    </AppShell>
  );
}

const STATUS_HELP: Record<string, string> = {
  processing: "We're reading your receipt and running the checks.",
  ready: "Waiting for the treasurer's review.",
  needs_review: "Waiting for the treasurer's review.",
  approved: "Approved. The treasurer will send payment.",
  paid: "Paid.",
  rejected: "This request was not approved.",
  needs_info: "The treasurer needs more information. See the reply below, then submit a corrected request.",
};

function Detail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: r, error } = useApi<RequestDetail>(`/requests/${id}`, (d) => d.status === "processing");
  const [delError, setDelError] = useState<ApiError | null>(null);
  if (error) return <ErrorNote error={error} />;
  if (!r) return <Spinner />;

  async function remove() {
    if (!confirm("Delete this request and its receipt? This can't be undone.")) return;
    try {
      await api(`/requests/${id}`, { method: "DELETE" });
      router.replace("/requests");
    } catch (e) {
      setDelError(e as ApiError);
    }
  }

  return (
    <div className="mx-auto grid max-w-6xl gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Link href="/requests" className="text-sm text-slate-500 hover:text-slate-800">← My requests</Link>
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-semibold">Request #{r.id}</h1>
          <StatusBadge status={r.status} />
        </div>
        <p className="text-sm text-slate-600">{STATUS_HELP[r.status]}</p>
        <Card title="Details">
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <dt className="text-slate-500">Purpose</dt><dd>{r.purpose}</dd>
            <dt className="text-slate-500">Event</dt><dd>{r.event ?? "—"}</dd>
            <dt className="text-slate-500">Amount</dt><dd>{money(r.amount_claimed)}</dd>
            <dt className="text-slate-500">Attendees</dt><dd>{r.attendees ?? "—"}</dd>
            <dt className="text-slate-500">Submitted</dt><dd>{date(r.created_at)}</dd>
            {r.decided_at && (<><dt className="text-slate-500">Decided</dt><dd>{date(r.decided_at)}</dd></>)}
          </dl>
        </Card>
        {r.reply && (
          <Card title="Reply from your treasurer">
            <p className="whitespace-pre-wrap text-sm text-slate-800">{r.reply}</p>
          </Card>
        )}
        <ErrorNote error={delError} />
        {!["approved", "paid"].includes(r.status) && <Button variant="ghost" onClick={remove}>Delete request</Button>}
      </div>
      <ReceiptViewer requestId={r.id} mime={r.file_mime} signedUrl={r.receipt_url} />
    </div>
  );
}
