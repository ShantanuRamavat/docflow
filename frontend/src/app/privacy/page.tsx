"use client";

import { signOut, useSession } from "next-auth/react";
import Link from "next/link";
import { useState } from "react";

import { Button, ErrorNote } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function Privacy() {
  const { status } = useSession();
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-12 text-slate-700">
      <Link href="/" className="text-sm text-slate-500">← DocFlow</Link>
      <h1 className="mb-6 mt-2 text-2xl font-semibold text-slate-900">What DocFlow stores</h1>
      <div className="space-y-4 text-sm leading-6">
        <p><b>Your account:</b> your Google email and name, your organization and your role (member or treasurer).</p>
        <p><b>Your requests:</b> the receipt file you upload (stored encrypted in AWS S3), what you typed (purpose, event, amount, attendees), the fields read from the receipt, the automated checks and recommendation, and the treasurer&apos;s decision and reply.</p>
        <p><b>Who can see it:</b> you, and the treasurers of your organization. Organizations can&apos;t see each other&apos;s data.</p>
        <p><b>AI processing:</b> receipts and request details are sent to an AI model provider (Google Gemini) to read the receipt and draft a recommendation. Usage and timing (not receipt images) are logged to Langfuse for monitoring cost and errors.</p>
        <p><b>Deleting:</b> you can delete any request that hasn&apos;t been approved from its page, or delete your account and all your requests below. Approved requests are part of your organization&apos;s financial records; ask your treasurer to remove them.</p>
      </div>
      {status === "authenticated" && (
        <div className="mt-10 rounded-xl border border-rose-200 bg-rose-50 p-5">
          <h2 className="font-semibold text-rose-900">Delete my account</h2>
          <p className="mt-1 text-sm text-rose-800">Removes your account, every request you submitted and their receipt files.</p>
          <ErrorNote error={error} />
          <Button variant="danger" className="mt-3" onClick={async () => {
            if (!confirm("Delete your account and all your requests? This can't be undone.")) return;
            try { await api("/me", { method: "DELETE" }); await signOut({ callbackUrl: "/" }); } catch (e) { setError(e as ApiError); }
          }}>Delete account</Button>
        </div>
      )}
    </main>
  );
}
