"use client";

import { useState } from "react";
import { attempt, Badge, Button, Confirm, Loading, PageTitle } from "@/components/ui";
import { UsageTable } from "@/components/usage-table";
import { api, refresh, type UsageRow, useApi, type User } from "@/lib/api";
import { bytes, count, when } from "@/lib/format";

type Overview = {
  users: number;
  active_users_30d: number;
  queued: number;
  running: number;
  succeeded_30d: number;
  failed_30d: number;
  average_job_seconds: number | null;
  storage_bytes: number;
  usage_30d: UsageRow[];
  signup_open: boolean;
};
type Entry = { id: string; user_id: string | null; action: string; detail: string; ip: string; created_at: string };

export default function AdminPage() {
  const { data: o, error } = useApi<Overview>("/admin/overview", { refreshInterval: 10_000 });
  const { data: me } = useApi<User>("/me");
  const [q, setQ] = useState("");
  const { data: users } = useApi<User[]>(`/admin/users?q=${encodeURIComponent(q)}`, { keepPreviousData: true });
  const { data: log } = useApi<Entry[]>("/admin/audit?limit=50");
  if (!o) return <Loading error={error} />;
  const ended = o.succeeded_30d + o.failed_30d;
  const change = async (u: User, body: Partial<User>) => {
    await api(`/admin/users/${u.id}`, "PATCH", body);
    await refresh("/admin");
  };
  return (
    <>
      <PageTitle title="Administration">{o.signup_open ? "Anyone who can reach this address can create an account." : "New accounts are turned off."}</PageTitle>
      <dl className="panel divide-line grid grid-cols-2 gap-y-5 p-5 md:grid-cols-4">
        {[
          ["Accounts", count(o.users)],
          ["Active in 30 days", count(o.active_users_30d)],
          ["Jobs waiting", count(o.queued)],
          ["Jobs running", count(o.running)],
          ["Jobs that worked, 30 days", ended ? `${Math.round((o.succeeded_30d / ended) * 100)}% of ${count(ended)}` : "None yet"],
          ["Jobs that failed, 30 days", count(o.failed_30d)],
          ["Average job time", o.average_job_seconds === null ? "None yet" : `${o.average_job_seconds} s`],
          ["Media stored", bytes(o.storage_bytes)],
        ].map(([k, v]) => (
          <div key={k}>
            <dt className="text-muted text-sm">{k}</dt>
            <dd className="mt-0.5 text-xl font-semibold">{v}</dd>
          </div>
        ))}
      </dl>
      {o.usage_30d.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-3 text-lg font-semibold">Usage in the last 30 days</h2>
          <UsageTable rows={o.usage_30d} />
        </section>
      )}
      <section className="mt-10">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">People</h2>
          <input className="input max-w-64" placeholder="Name or email" aria-label="Search people" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <ul className="panel divide-line divide-y">
          {users?.map((u) => (
            <li key={u.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
              <div className="min-w-0 flex-1 basis-56">
                <p className="truncate font-medium">
                  {u.name} {u.role === "admin" && <Badge tone="accent">Administrator</Badge>} {!u.is_active && <Badge tone="bad">Deactivated</Badge>}
                </p>
                <p className="text-muted truncate text-sm">
                  {u.email}, joined {when(u.created_at)}
                </p>
              </div>
              {u.id !== me?.id && (
                <>
                  <Confirm
                    title={u.role === "admin" ? `Remove ${u.name} as administrator?` : `Make ${u.name} an administrator?`}
                    body={u.role === "admin" ? "They keep their account and files." : "They will see everyone's email and can deactivate accounts."}
                    action={u.role === "admin" ? "Remove" : "Make administrator"}
                    onConfirm={() => change(u, { role: u.role === "admin" ? "user" : "admin" })}
                    trigger={(open) => (
                      <Button size="sm" onClick={open}>
                        {u.role === "admin" ? "Remove as administrator" : "Make administrator"}
                      </Button>
                    )}
                  />
                  <Button size="sm" onClick={() => attempt(() => change(u, { is_active: !u.is_active }))}>
                    {u.is_active ? "Deactivate" : "Activate"}
                  </Button>
                </>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Security log</h2>
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-xl text-left text-sm">
            <thead>
              <tr>
                {["When", "Event", "Account", "Address"].map((h) => (
                  <th key={h} scope="col" className="px-4 py-2.5 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {log?.map((e) => (
                <tr key={e.id} className="border-line border-t">
                  <td className="px-4 py-2 whitespace-nowrap">{when(e.created_at)}</td>
                  <td className="px-4">
                    {e.action} <span className="text-muted">{e.detail}</span>
                  </td>
                  <td className="text-muted px-4">{users?.find((u) => u.id === e.user_id)?.email ?? e.user_id?.slice(0, 8) ?? "Unknown"}</td>
                  <td className="text-muted px-4">{e.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
