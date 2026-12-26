"use client";

import { AudioLines, FileText, type LucideIcon, WandSparkles } from "lucide-react";
import Link from "next/link";
import { JobList } from "@/components/jobs";
import { Loading, Notice, PageTitle } from "@/components/ui";
import { type MediaPage, type ModelCenter, type Usage, useApi, type User, type VoiceList } from "@/lib/api";
import { bytes, clock, count } from "@/lib/format";

const TOOLS: { href: string; icon: LucideIcon; title: string; text: string }[] = [
  { href: "/speech", icon: AudioLines, title: "Text to speech", text: "Turn a script into a voiceover, with one voice or a whole cast." },
  { href: "/transcribe", icon: FileText, title: "Speech to text", text: "Get a transcript or subtitles from a recording or video." },
  { href: "/enhance", icon: WandSparkles, title: "Audio clean-up", text: "Remove noise, even out volume and hit platform loudness." },
];

export default function Home() {
  const { data: user } = useApi<User>("/me");
  const { data: usage, error } = useApi<Usage>("/usage");
  const { data: media } = useApi<MediaPage>("/media?limit=1");
  const { data: voices } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  const { data: models } = useApi<ModelCenter>("/models");
  const sum = (kind: string, field: "characters" | "audio_seconds") =>
    usage?.rows.filter((r) => r.kind === kind).reduce((n, r) => n + r[field], 0) ?? 0;

  return (
    <>
      <PageTitle title={`Hello, ${user?.name.split(" ")[0] ?? ""}`} />
      {models && !models.packs.some((p) => p.installed) && (
        <div className="mb-6">
          <Notice>
            No speech models are installed on this server yet. Whoever runs it needs to download them once: <code>python -m app.cli download-models</code>
          </Notice>
        </div>
      )}
      <ul className="grid gap-3 md:grid-cols-3">
        {TOOLS.map((t) => (
          <li key={t.href}>
            <Link href={t.href} className="panel hover:border-accent block h-full p-5 transition-colors">
              <t.icon className="text-accent size-6" aria-hidden />
              <h2 className="mt-3 font-semibold">{t.title}</h2>
              <p className="text-muted mt-1 text-sm">{t.text}</p>
            </Link>
          </li>
        ))}
      </ul>
      {voices && !voices.voices.some((v) => v.languages.includes("km")) && (
        <p className="text-muted mt-4 text-sm">
          Working in Khmer?{" "}
          <Link href="/languages" className="text-accent font-medium underline">
            Read aloud and transcribe for free on the Languages page
          </Link>
        </p>
      )}
      <div className="mt-10 grid gap-10 lg:grid-cols-[1fr_17rem]">
        <section className="min-w-0">
          <h2 className="mb-3 text-lg font-semibold">Recent work</h2>
          <JobList limit={8} empty="What you make will show up here." />
        </section>
        <section className="min-w-0">
          <h2 className="mb-3 text-lg font-semibold">This month</h2>
          {usage ? (
            <dl className="divide-line divide-y text-sm">
              {[
                ["Characters spoken", count(sum("tts", "characters"))],
                ["Audio transcribed", clock(sum("stt", "audio_seconds"))],
                ["Audio cleaned up", clock(sum("enhance", "audio_seconds"))],
                ["Cloud spending", `$${usage.cloud_spend_usd.toFixed(2)} of $${usage.cloud_budget_usd.toFixed(2)}`],
                ["Storage", media ? `${bytes(media.used_bytes)} of ${bytes(media.quota_bytes)}` : ""],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 py-2.5">
                  <dt className="text-muted">{k}</dt>
                  <dd className="font-medium">{v}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <Loading error={error} />
          )}
        </section>
      </div>
    </>
  );
}
