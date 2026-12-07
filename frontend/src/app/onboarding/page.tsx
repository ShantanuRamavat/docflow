"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import AppShell from "@/components/AppShell";
import { Button, Card, ErrorNote, Field, inputClass } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";

export default function Onboarding() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function go(path: string, body: object) {
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>(path, { method: "POST", body: JSON.stringify(body) });
      router.replace(me.role === "treasurer" ? "/settings" : "/submit");
    } catch (e) {
      setError(e as ApiError);
      setBusy(false);
    }
  }

  return (
    <AppShell allowNoOrg>
      <div className="mx-auto max-w-3xl">
        <h1 className="mb-6 text-2xl font-semibold">Get started</h1>
        <ErrorNote error={error} />
        <div className="mt-4 grid gap-6 md:grid-cols-2">
          <Card title="I'm a member">
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); go("/orgs/join", { invite_code: code }); }}>
              <Field label="Invite code" hint="Ask your treasurer for your org's code.">
                <input className={inputClass} value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. K3XQ9ZPA" />
              </Field>
              <Button type="submit" disabled={busy || code.trim().length < 4}>Join organization</Button>
            </form>
          </Card>
          <Card title="I'm a treasurer">
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); go("/orgs", { name, with_defaults: true }); }}>
              <Field label="Organization name" hint="We'll start you with common budget categories and rules you can edit.">
                <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} placeholder="UMD Robotics Club" />
              </Field>
              <Button type="submit" disabled={busy || name.trim().length < 2}>Create organization</Button>
            </form>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
