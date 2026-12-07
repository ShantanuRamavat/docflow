import SignIn from "@/components/SignIn";
import { devLoginEnabled } from "@/lib/auth";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-6 py-16">
      <div className="mb-3 flex items-center gap-2 text-sm font-medium text-indigo-700">
        <span className="grid h-7 w-7 place-items-center rounded-md bg-indigo-600 text-white">D</span> DocFlow
      </div>
      <h1 className="max-w-3xl text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
        Student org reimbursements, reviewed before you open them.
      </h1>
      <p className="mt-5 max-w-2xl text-lg text-slate-600">
        Members upload a receipt and say what it was for. An AI agent reads it, checks your budget, your spending rules
        and past requests for duplicates, then recommends a decision and drafts the reply. You approve in one click.
      </p>
      <div className="mt-8">
        <SignIn google={Boolean(process.env.GOOGLE_CLIENT_ID)} dev={devLoginEnabled} />
      </div>
      <dl className="mt-14 grid gap-6 sm:grid-cols-3">
        {[
          ["Rules checked in code", "Food caps, banned items, receipt age and pre-approval limits are exact checks. The agent can never approve a request that breaks one."],
          ["Duplicates and budgets", "Every receipt is matched against past requests and the remaining budget for its category."],
          ["You stay in charge", "Approve, edit the drafted reply or override. Every decision is logged."],
        ].map(([t, d]) => (
          <div key={t} className="rounded-xl border border-slate-200 bg-white p-5">
            <dt className="font-medium text-slate-900">{t}</dt>
            <dd className="mt-2 text-sm text-slate-600">{d}</dd>
          </div>
        ))}
      </dl>
    </main>
  );
}
