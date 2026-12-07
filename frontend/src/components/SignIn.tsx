"use client";

import { signIn, useSession } from "next-auth/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

export default function SignIn({ google, dev }: { google: boolean; dev: boolean }) {
  const { status } = useSession();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");

  useEffect(() => {
    if (status !== "authenticated") return;
    api<Me>("/me")
      .then((me) => router.replace(!me.org_id ? "/onboarding" : me.role === "treasurer" ? "/inbox" : "/requests"))
      .catch(() => undefined);
  }, [status, router]);

  if (status === "authenticated") return <p className="text-sm text-slate-500">Signing you in…</p>;
  return (
    <div className="flex flex-col gap-4">
      {google && (
        <Button className="w-fit px-5 py-2.5" onClick={() => signIn("google")}>
          Sign in with Google
        </Button>
      )}
      {dev && (
        <form
          className="flex max-w-xl flex-wrap items-end gap-2 rounded-xl border border-dashed border-slate-300 p-4"
          onSubmit={(e) => {
            e.preventDefault();
            signIn("dev", { email, name, callbackUrl: "/" });
          }}
        >
          <p className="w-full text-xs font-medium uppercase tracking-wide text-slate-500">Local dev login</p>
          <input className={`${inputClass} w-56`} placeholder="email@umd.edu" value={email} onChange={(e) => setEmail(e.target.value)} />
          <input className={`${inputClass} w-40`} placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <Button variant="secondary" type="submit">Sign in</Button>
        </form>
      )}
      {!google && !dev && <p className="text-sm text-rose-700">No sign-in method is configured. Set GOOGLE_CLIENT_ID/SECRET.</p>}
      <p className="text-xs text-slate-500">
        By signing in you agree to how we handle receipts: <Link href="/privacy" className="underline">what we store</Link>.
      </p>
    </div>
  );
}
