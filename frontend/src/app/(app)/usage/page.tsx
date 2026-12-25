"use client";

import Link from "next/link";
import { Empty, Loading, PageTitle } from "@/components/ui";
import { UsageTable } from "@/components/usage-table";
import { type Usage, useApi } from "@/lib/api";

export default function UsagePage() {
  const { data, error } = useApi<Usage>("/usage");
  if (!data) return <Loading error={error} />;
  const month = new Date(data.since).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
  const { cloud_spend_usd: spent, cloud_budget_usd: budget } = data;
  return (
    <>
      <PageTitle title="Usage">{month}. Work done on this server is free. Cloud costs are estimates; your provider’s invoice is what counts.</PageTitle>
      <section className="panel mb-6 max-w-xl p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold">Cloud spending</h2>
          <p>
            <strong>${spent.toFixed(2)}</strong> <span className="text-muted">of ${budget.toFixed(2)}</span>
          </p>
        </div>
        <progress className="accent-accent mt-3 w-full" aria-label="Share of your monthly limit used" value={budget > 0 ? Math.min(1, spent / budget) : 0} />
        <p className="text-muted mt-2 text-sm">
          New cloud jobs stop at the limit.{" "}
          <Link href="/settings#limit" className="text-accent font-medium underline">
            Change it
          </Link>
        </p>
      </section>
      {data.rows.length ? <UsageTable rows={data.rows} /> : <Empty title="Nothing used this month" />}
    </>
  );
}
