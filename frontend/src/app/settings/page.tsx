"use client";

import { useState } from "react";

import AppShell, { useMe } from "@/components/AppShell";
import { Button, Card, ErrorNote, inputClass, Spinner } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import type { BudgetStatus, Me, Rule } from "@/lib/types";

type Catalog = { rule_type: string; label: string; params: Record<string, string | { multi_select: string[] }>; action_if_failed: string }[];

export default function Settings() {
  return (
    <AppShell treasurerOnly>
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold">Org setup</h1>
        <div className="grid gap-6 lg:grid-cols-2">
          <Budgets />
          <Rules />
          <Invite />
          <Members />
        </div>
      </div>
    </AppShell>
  );
}

function SaveBar({ busy, saved, error, onSave }: { busy: boolean; saved: boolean; error: ApiError | null; onSave: () => void }) {
  return (
    <div className="mt-4 flex items-center gap-3">
      <Button disabled={busy} onClick={onSave}>{busy ? "Saving…" : "Save"}</Button>
      {saved && <span className="text-sm text-emerald-700">Saved</span>}
      <ErrorNote error={error} />
    </div>
  );
}

function useSaver() {
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  async function run(fn: () => Promise<void>) {
    setBusy(true); setSaved(false); setError(null);
    try { await fn(); setSaved(true); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  }
  return { busy, saved, error, run };
}

function Budgets() {
  const { data } = useApi<BudgetStatus[]>("/org/budgets");
  const [rows, setRows] = useState<{ category: string; allocated: string }[] | null>(null);
  const s = useSaver();
  if (!data) return <Card title="Budget categories"><Spinner /></Card>;
  const list = rows ?? data.map((b) => ({ category: b.category, allocated: String(b.allocated) }));
  const update = (i: number, k: "category" | "allocated", v: string) => setRows(list.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <Card title="Budget categories">
      <p className="mb-3 text-sm text-slate-600">The agent picks one of these for each request and checks the remaining amount.</p>
      <div className="space-y-2">
        {list.map((r, i) => (
          <div key={i} className="grid grid-cols-[1fr_9rem_2rem] gap-2">
            <input className={inputClass} value={r.category} onChange={(e) => update(i, "category", e.target.value)} />
            <input className={inputClass} type="number" min="0" step="0.01" value={r.allocated} onChange={(e) => update(i, "allocated", e.target.value)} />
            <button className="text-slate-400 hover:text-rose-600" onClick={() => setRows(list.filter((_, j) => j !== i))}>✕</button>
          </div>
        ))}
      </div>
      <Button variant="ghost" className="mt-2" onClick={() => setRows([...list, { category: "", allocated: "0" }])}>+ Category</Button>
      <SaveBar {...s} onSave={() => s.run(async () => {
        await api("/org/budgets", { method: "PUT", body: JSON.stringify(list.filter((r) => r.category.trim()).map((r) => ({ category: r.category, allocated: Number(r.allocated) }))) });
      })} />
    </Card>
  );
}

function Rules() {
  const { data: catalog } = useApi<Catalog>("/org/rule-types");
  const { data } = useApi<Rule[]>("/org/rules");
  const [rules, setRules] = useState<Rule[] | null>(null);
  const s = useSaver();
  if (!catalog || !data) return <Card title="Spending rules"><Spinner /></Card>;
  const list = rules ?? data;
  const byType = (t: string) => list.find((r) => r.rule_type === t);
  const upsert = (t: string, patch: Partial<Rule>) => {
    const cur = byType(t);
    setRules(cur ? list.map((r) => (r.rule_type === t ? { ...r, ...patch } : r)) : [...list, { rule_type: t, params: {}, enabled: true, ...patch }]);
  };

  return (
    <Card title="Spending rules">
      <p className="mb-3 text-sm text-slate-600">Checked exactly in code on every request. A request that breaks one can&apos;t be approved by the agent.</p>
      <ul className="space-y-4">
        {catalog.map((c) => {
          const r = byType(c.rule_type);
          const on = Boolean(r?.enabled);
          return (
            <li key={c.rule_type} className="rounded-lg border border-slate-200 p-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <input type="checkbox" checked={on} onChange={(e) => upsert(c.rule_type, { enabled: e.target.checked })} />
                {c.label}
                <span className="ml-auto text-xs font-normal text-slate-500">if broken: {c.action_if_failed === "reject" ? "reject" : "ask for info"}</span>
              </label>
              {on && (
                <div className="mt-2 flex flex-wrap gap-3 pl-6">
                  {Object.entries(c.params).map(([p, kind]) => typeof kind === "object" ? (
                    <div key={p} className="flex flex-wrap gap-2">
                      {kind.multi_select.map((opt) => {
                        const vals = (r?.params[p] as string[] | undefined) ?? [];
                        return (
                          <label key={opt} className="flex items-center gap-1 text-sm">
                            <input type="checkbox" checked={vals.includes(opt)}
                              onChange={(e) => upsert(c.rule_type, { params: { ...r?.params, [p]: e.target.checked ? [...vals, opt] : vals.filter((v) => v !== opt) } })} />
                            {opt}
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <input key={p} className={`${inputClass} w-36`} type="number" step={kind === "integer" ? "1" : "0.01"} placeholder={p.replaceAll("_", " ")}
                      value={(r?.params[p] as number | undefined) ?? ""}
                      onChange={(e) => upsert(c.rule_type, { params: { ...r?.params, [p]: e.target.value === "" ? undefined : Number(e.target.value) } })} />
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <SaveBar {...s} onSave={() => s.run(async () => {
        const saved = await api<Rule[]>("/org/rules", { method: "PUT", body: JSON.stringify(list.filter((r) => r.enabled).map(({ rule_type, params, enabled }) => ({ rule_type, params, enabled }))) });
        setRules(saved);
      })} />
    </Card>
  );
}

function Invite() {
  const me = useMe();
  const [code, setCode] = useState(me.org?.invite_code ?? "");
  return (
    <Card title="Invite members">
      <p className="text-sm text-slate-600">Members sign in, choose &quot;I&apos;m a member&quot; and enter this code.</p>
      <div className="mt-3 flex items-center gap-3">
        <code className="rounded-lg bg-slate-100 px-3 py-2 text-lg font-semibold tracking-widest">{code}</code>
        <Button variant="secondary" onClick={async () => setCode((await api<{ invite_code: string }>("/org/invite-code", { method: "POST" })).invite_code)}>
          New code
        </Button>
      </div>
    </Card>
  );
}

function Members() {
  const me = useMe();
  const { data, reload } = useApi<Me[]>("/org/members");
  return (
    <Card title="Members">
      {!data ? <Spinner /> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.map((u) => (
            <li key={u.id} className="flex items-center gap-3 py-2">
              <span className="flex-1">{u.name ?? u.email} <span className="text-slate-400">{u.email}</span></span>
              <select className={`${inputClass} w-32`} value={u.role} disabled={u.id === me.id}
                onChange={async (e) => { await api(`/org/members/${u.id}/role`, { method: "PUT", body: JSON.stringify({ role: e.target.value }) }); reload(); }}>
                <option value="member">member</option>
                <option value="treasurer">treasurer</option>
              </select>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
