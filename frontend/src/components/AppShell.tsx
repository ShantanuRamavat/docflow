"use client";

import { signOut, useSession } from "next-auth/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect } from "react";

import { Spinner } from "@/components/ui";
import { useApi } from "@/lib/api";
import type { Me } from "@/lib/types";

const MeContext = createContext<Me | null>(null);
export const useMe = () => {
  const me = useContext(MeContext);
  if (!me) throw new Error("useMe outside AppShell");
  return me;
};

const TREASURER_NAV = [
  { href: "/inbox", label: "Inbox" },
  { href: "/dashboard", label: "Budget & metrics" },
  { href: "/settings", label: "Org setup" },
  { href: "/submit", label: "Submit receipt" },
  { href: "/requests", label: "My requests" },
];
const MEMBER_NAV = [
  { href: "/submit", label: "Submit receipt" },
  { href: "/requests", label: "My requests" },
];

export default function AppShell({ children, treasurerOnly = false, allowNoOrg = false }: {
  children: React.ReactNode; treasurerOnly?: boolean; allowNoOrg?: boolean;
}) {
  const { status } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const { data: me, error } = useApi<Me>(status === "authenticated" ? "/me" : null);

  useEffect(() => {
    if (status === "unauthenticated") router.replace("/");
    else if (me && !me.org_id && !allowNoOrg) router.replace("/onboarding");
  }, [status, me, allowNoOrg, router]);

  if (error) {
    return <div className="mx-auto max-w-xl p-10 text-sm text-rose-700">Could not load your account: {error.message}</div>;
  }
  if (status !== "authenticated" || !me || (!me.org_id && !allowNoOrg)) return <Spinner />;

  const nav = me.role === "treasurer" ? TREASURER_NAV : MEMBER_NAV;
  return (
    <MeContext.Provider value={me}>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <Link href={me.role === "treasurer" ? "/inbox" : "/requests"} className="flex items-center gap-2 font-semibold text-slate-900">
            <span className="grid h-7 w-7 place-items-center rounded-md bg-indigo-600 text-sm text-white">D</span>
            DocFlow
          </Link>
          {me.org && <span className="text-sm text-slate-500">{me.org.name}</span>}
          {me.org_id && (
            <nav className="flex flex-wrap gap-1">
              {nav.map((n) => (
                <Link
                  key={n.href}
                  href={n.href}
                  className={`rounded-md px-3 py-1.5 text-sm ${pathname.startsWith(n.href) ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-100"}`}
                >
                  {n.label}
                </Link>
              ))}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-3 text-sm">
            <Link href="/privacy" className="text-slate-500 hover:text-slate-800">Privacy</Link>
            <span className="hidden text-slate-500 sm:inline">{me.email}</span>
            <button onClick={() => signOut({ callbackUrl: "/" })} className="text-slate-600 hover:text-slate-900">Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">
        {treasurerOnly && me.role !== "treasurer" ? (
          <p className="text-sm text-slate-600">This page is for treasurers.</p>
        ) : (
          children
        )}
      </main>
    </MeContext.Provider>
  );
}
