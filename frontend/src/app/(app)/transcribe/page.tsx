"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { JobList } from "@/components/jobs";
import { MediaPicker } from "@/components/media-picker";
import { ProjectSelect } from "@/components/project-select";
import { TranscriptList } from "@/components/transcript-list";
import { attempt, Button, Field, Loading, Notice, PageTitle, Select } from "@/components/ui";
import { ApiError, api, type Media, type ModelCenter, type ProviderId, refresh, type TranscriptSummary, useApi } from "@/lib/api";
import { LANGUAGES, language, forPrice, PROVIDERS } from "@/lib/format";

type Estimate = { provider: ProviderId; status: string; cost_usd: number };

export default function TranscribePage() {
  const { data: models } = useApi<ModelCenter>("/models");
  const { data: transcripts, error } = useApi<TranscriptSummary[]>("/transcripts");
  const [media, setMedia] = useState<Media | null>(null);
  const [lang, setLang] = useState("");
  const [provider, setProvider] = useState("auto");
  const [words, setWords] = useState("");
  const [project, setProject] = useState("");
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  const base = media && { media_id: media.id, language: lang || null, provider };
  const key = JSON.stringify(base);
  useEffect(() => {
    setEstimate(null);
    setProblem("");
    const body = JSON.parse(key);
    if (!body) return;
    let stale = false;
    api<Estimate>("/stt/estimate", "POST", body).then(
      (e) => !stale && setEstimate(e),
      (e) => !stale && setProblem(e instanceof ApiError ? e.message : "This can't be checked right now."),
    );
    return () => {
      stale = true;
    };
  }, [key]);

  async function start() {
    setBusy(true);
    const vocabulary = [...new Set(words.split(/[\n,]/).map((w) => w.trim().slice(0, 50)).filter(Boolean))].slice(0, 100);
    const ok = await attempt(async () => {
      await api("/stt", "POST", { ...base, vocabulary, project_id: project || null, approved_cost_usd: estimate?.cost_usd ?? 0 });
      await refresh("/jobs");
    }, "Transcription started.");
    if (ok) setMedia(null);
    setBusy(false);
  }

  const cloud = models?.providers.filter((p) => p.is_cloud && p.connected) ?? [];
  const uses = estimate?.provider ?? provider;
  return (
    <>
      <PageTitle title="Speech to text">Get an editable transcript with timing, ready to export as text or subtitles.</PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0 space-y-3">
          <MediaPicker value={media} onChange={setMedia} projectId={project} />
          {estimate?.status === "experimental" && (
            <Notice>{language(lang)} is experimental on this server, so expect mistakes. A cloud provider gives better results.</Notice>
          )}
          {problem && (
            <Notice>
              {problem}{" "}
              {problem.includes("Model center") && (
                <Link href="/models" className="text-accent font-medium underline">
                  Open the Model center
                </Link>
              )}
              {lang === "km" && (
                <>
                  {" "}Or{" "}
                  <Link href="/languages" className="text-accent font-medium underline">
                    transcribe Khmer for free on the Languages page
                  </Link>
                  .
                </>
              )}
            </Notice>
          )}
          {media && (
            <Button kind="primary" busy={busy} disabled={!estimate} onClick={start}>
              {estimate && estimate.cost_usd > 0 ? `Transcribe ${forPrice(estimate.cost_usd)}` : "Transcribe"}
            </Button>
          )}
        </div>
        <section aria-label="Transcription settings" className="space-y-5">
          <Field label="Language spoken">
            {(id) => (
              <Select id={id} value={lang} onChange={(e) => setLang(e.target.value)}>
                <option value="">Detect it</option>
                {Object.entries(LANGUAGES).map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {cloud.length > 0 && (
            <Field label="Transcribe with" hint={estimate && provider === "auto" ? `Uses ${PROVIDERS[estimate.provider]}.` : undefined}>
              {(id) => (
                <Select id={id} value={provider} onChange={(e) => setProvider(e.target.value)}>
                  <option value="auto">Automatic</option>
                  <option value="local">{PROVIDERS.local}</option>
                  {cloud.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          {cloud.some((p) => p.id === uses) && (
            <Field label="Names and special words" hint="Separate them with commas.">
              {(id) => <textarea id={id} className="input min-h-20" value={words} onChange={(e) => setWords(e.target.value)} />}
            </Field>
          )}
          <ProjectSelect value={project} onChange={setProject} />
        </section>
      </div>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Recent jobs</h2>
        <JobList type="stt" limit={4} empty="Nothing transcribed yet." />
      </section>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Transcripts</h2>
        {transcripts ? <TranscriptList items={transcripts} /> : <Loading error={error} />}
      </section>
    </>
  );
}
