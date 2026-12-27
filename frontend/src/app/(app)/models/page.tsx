"use client";

import Link from "next/link";
import { useState } from "react";
import { attempt, Badge, Button, Confirm, Field, Loading, PageTitle, toast } from "@/components/ui";
import { api, type ModelCenter, type Provider, refresh, useApi, type VoiceList } from "@/lib/api";
import { language, plural } from "@/lib/format";

const ABOUT: Record<string, { text: string; keys?: string }> = {
  local: { text: "Free, private and always available. Nothing leaves this server." },
  azure: { text: "Khmer and all other listed languages, with speaking styles on some voices.", keys: "https://portal.azure.com/#create/Microsoft.CognitiveServicesSpeechServices" },
  elevenlabs: { text: "Very natural voices that each speak every listed language, Khmer included.", keys: "https://elevenlabs.io/app/settings/api-keys" },
};
const LICENSE = {
  yes: <Badge tone="good">Commercial use allowed</Badge>,
  attribution: <Badge tone="good">Commercial use with credit</Badge>,
  unverified: <Badge tone="warn">License not verified</Badge>,
};

export default function ModelsPage() {
  const { data, error } = useApi<ModelCenter>("/models");
  const { data: voices } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  if (!data) return <Loading error={error} />;

  const khmer = (
    <Link href="/languages" className="text-accent font-medium underline">
      Free on the Languages page
    </Link>
  );
  const speech = (code: string) => {
    const list = voices?.voices.filter((v) => v.languages.includes(code)) ?? [];
    if (list.length === 0 && code === "km") return khmer;
    if (list.length === 0) return <span className="text-muted">Needs a cloud provider</span>;
    return list.some((v) => v.status === "supported") ? <Badge tone="good">Ready</Badge> : <Badge tone="warn">Experimental</Badge>;
  };
  const cloud = data.providers.some((p) => p.is_cloud && p.connected);
  const text = (local: string | null, code: string) => {
    if (local === "supported" || cloud) return <Badge tone="good">Ready</Badge>;
    if (code === "km") return khmer;
    return local ? <Badge tone="warn">Experimental</Badge> : <span className="text-muted">Needs a cloud provider</span>;
  };

  return (
    <>
      <PageTitle title="Model center">Choose where speech is made. Your keys are encrypted, used only for your own work, and never shown again.</PageTitle>
      <ul className="space-y-3">
        {data.providers.map((p) => (
          <ProviderCard key={p.id} provider={p} />
        ))}
      </ul>
      <section className="mt-10">
        <h2 className="mb-1 text-lg font-semibold">Languages</h2>
        <p className="text-muted mb-3 text-sm">What works for you right now. Experimental means we tested it and heard mistakes, or couldn’t test it.</p>
        <div className="panel overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left">
                {["Language", "Text to speech", "Speech to text"].map((h) => (
                  <th key={h} scope="col" className="px-4 py-2.5 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.languages.map((l) => (
                <tr key={l.code} className="border-line border-t">
                  <th scope="row" className="px-4 py-2 text-left font-medium">
                    {l.name}
                  </th>
                  <td className="px-4">{speech(l.code)}</td>
                  <td className="px-4">{text(l.local_stt, l.code)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Models on this server</h2>
        <ul className="panel divide-line divide-y text-sm">
          {data.packs.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
              <div className="min-w-0 flex-1 basis-60">
                <p className="font-medium break-words">{p.id}</p>
                <p className="text-muted">
                  {p.purpose}
                  {p.languages.length > 0 && `: ${p.languages.map(language).join(", ")}`}
                </p>
              </div>
              <span className="text-muted">{p.license}</span>
              {LICENSE[p.commercial_use]}
              <Badge tone={p.installed ? "good" : "muted"}>{p.installed ? "Installed" : `Not installed, ${p.size_mb} MB`}</Badge>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function ProviderCard({ provider: p }: { provider: Provider }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const about = ABOUT[p.id];
  const reload = () => refresh("/models", "/voices");

  async function connect(form: FormData) {
    setBusy(true);
    const ok = await attempt(async () => {
      const r = await api<{ voices: number }>(`/models/providers/${p.id}`, "PUT", Object.fromEntries(form));
      toast(`${p.name} is connected with ${plural(r.voices, "voice")}.`);
      await reload();
    });
    if (ok) setOpen(false);
    setBusy(false);
  }

  return (
    <li className="panel p-5">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-64">
          <h2 className="font-semibold">
            {p.name} {p.is_cloud && p.connected && <Badge tone="good">Connected{p.region && `, ${p.region}`}</Badge>}
          </h2>
          <p className="text-muted mt-1">{about?.text}</p>
          {p.is_cloud && (
            <p className="text-muted mt-1 text-sm">
              Roughly ${p.usd_per_1k_chars.toFixed(3)} per 1,000 characters and ${p.usd_per_audio_hour.toFixed(2)} per hour transcribed, billed by {p.name}.
            </p>
          )}
        </div>
        {p.is_cloud && (
          <div className="flex gap-2">
            {p.connected && (
              <>
                <Button
                  size="sm"
                  onClick={() => attempt(async () => toast(`Working: ${plural((await api<{ voices: number }>(`/models/providers/${p.id}/check`, "POST")).voices, "voice")} available.`))}
                >
                  Test
                </Button>
                <Confirm
                  title={`Disconnect ${p.name}?`}
                  body="Your saved key is deleted. Audio you already made stays."
                  action="Disconnect"
                  onConfirm={async () => {
                    await api(`/models/providers/${p.id}`, "DELETE");
                    await reload();
                  }}
                  trigger={(ask) => (
                    <Button size="sm" onClick={ask}>
                      Disconnect
                    </Button>
                  )}
                />
              </>
            )}
            <Button size="sm" kind={p.connected ? "plain" : "primary"} aria-expanded={open} onClick={() => setOpen(!open)}>
              {p.connected ? "Replace key" : "Connect"}
            </Button>
          </div>
        )}
      </div>
      {open && (
        <form
          className="border-line mt-4 flex flex-wrap items-end gap-3 border-t pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            connect(new FormData(e.currentTarget));
          }}
        >
          <div className="min-w-60 flex-1">
            <Field label="Key">{(id) => <input id={id} name="key" type="password" className="input" required minLength={8} autoComplete="off" />}</Field>
          </div>
          {p.id === "azure" && (
            <div className="w-48">
              <Field label="Region">
                {(id) => <input id={id} name="region" className="input" required placeholder="southeastasia" defaultValue={p.region ?? ""} autoCapitalize="none" />}
              </Field>
            </div>
          )}
          <Button type="submit" kind="primary" busy={busy}>
            Check and save
          </Button>
          <a href={about?.keys} target="_blank" rel="noreferrer" className="text-accent w-full text-sm font-medium underline">
            Get a key from {p.name}
          </a>
        </form>
      )}
    </li>
  );
}
