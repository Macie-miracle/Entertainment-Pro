"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { JobList } from "@/components/jobs";
import { ProjectSelect } from "@/components/project-select";
import { attempt, Button, Field, Loading, Notice, PageTitle, Select, Slider } from "@/components/ui";
import { VoiceDialog } from "@/components/voices";
import { ApiError, api, refresh, useApi, type Voice, type VoiceList } from "@/lib/api";
import { count, FORMATS, LANGUAGES, forPrice, PROVIDERS } from "@/lib/format";

const LIMIT = 50_000;
type Draft = {
  text: string;
  language: string;
  voice: string;
  cast: Record<string, string>;
  preference: string;
  gender: string;
  speed: number;
  pitch: number;
  pause: number;
  style: string;
  format: string;
  project: string;
};
const START: Draft = {
  text: "", language: "en", voice: "", cast: {}, preference: "balanced", gender: "", speed: 1, pitch: 0, pause: 0.25, style: "", format: "mp3", project: "",
}; // prettier-ignore
type Estimate = { characters: number; cost_usd: number; voice: Voice; speakers: string[]; reading: string | null };

export default function SpeechPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Speech />
    </Suspense>
  );
}

function Speech() {
  const params = useSearchParams();
  const { data: voices } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [choosing, setChoosing] = useState<string | null>(null); // "" is the main voice, otherwise a speaker's name

  useEffect(() => {
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem("speech-draft") ?? "{}");
    } catch {}
    const lang = params.get("language");
    const linked = lang && lang in LANGUAGES ? { language: lang, voice: params.get("voice") ?? "", cast: {}, style: "" } : {};
    const project = params.get("project");
    setDraft({ ...START, ...saved, ...linked, ...(project ? { project } : {}) });
  }, [params]);

  useEffect(() => {
    if (!draft) return;
    localStorage.setItem("speech-draft", JSON.stringify(draft));
  }, [draft]);

  const plan = draft && {
    text: draft.text,
    language: draft.language,
    voice_id: draft.voice || null,
    speaker_voices: draft.cast,
    preference: draft.preference,
    gender: draft.gender || null,
  };
  const planKey = JSON.stringify(plan);
  useEffect(() => {
    // An old price must never be the one that gets approved.
    setEstimate(null);
    setProblem("");
    const body = JSON.parse(planKey);
    if (!body?.text.trim()) return;
    let stale = false;
    const t = setTimeout(async () => {
      try {
        const e = await api<Estimate>("/tts/estimate", "POST", body);
        if (!stale) setEstimate(e);
      } catch (e) {
        if (!stale) setProblem(e instanceof ApiError ? e.message : "The voice can't be checked right now.");
      }
    }, 400);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [planKey]);

  if (!draft) return <Loading />;
  const set = (change: Partial<Draft>) => setDraft((d) => d && { ...d, ...change });
  const find = (id: string | undefined) => voices?.voices.find((v) => v.id === id);
  const main = find(draft.voice) ?? estimate?.voice;
  const speakers = estimate?.speakers ?? [];

  async function generate() {
    if (!draft || !plan || !estimate) return;
    setBusy(true);
    await attempt(async () => {
      await api("/tts", "POST", {
        ...plan,
        speed: draft.speed,
        pitch: draft.pitch,
        pause: draft.pause,
        style: draft.style || null,
        format: draft.format,
        project_id: draft.project || null,
        approved_cost_usd: estimate.cost_usd,
      });
      await refresh("/jobs");
    }, "Your speech is being made.");
    setBusy(false);
  }

  return (
    <>
      <PageTitle title="Text to speech">Write or paste a script. For a conversation, start each line with a name in brackets, like [Sokha]: Hello.</PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0">
          <div className="panel focus-within:border-accent">
            <textarea
              aria-label="Script"
              lang={draft.language}
              dir="auto"
              maxLength={LIMIT}
              className="block min-h-72 w-full resize-y rounded-xl bg-transparent px-5 py-4 text-lg leading-relaxed outline-none"
              placeholder="Type your script here"
              value={draft.text}
              onChange={(e) => set({ text: e.target.value })}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && estimate && !busy) generate();
              }}
            />
            <div className="border-line flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3">
              <p className="text-muted text-sm">
                {count(draft.text.length)} of {count(LIMIT)} characters
              </p>
              <Button kind="primary" busy={busy} disabled={!estimate} onClick={generate} title="Ctrl Enter">
                {estimate && estimate.cost_usd > 0 ? `Generate ${forPrice(estimate.cost_usd)}` : "Generate speech"}
              </Button>
            </div>
          </div>
          {problem && (
            <div className="mt-3">
              <Notice>
                {problem}{" "}
                {problem.includes("Model center") && (
                  <Link href="/models" className="text-accent font-medium underline">
                    Open the Model center
                  </Link>
                )}
                {draft.language === "km" && (
                  <>
                    {" "}Or{" "}
                    <Link href="/languages" className="text-accent font-medium underline">
                      read Khmer aloud for free on the Languages page
                    </Link>
                    .
                  </>
                )}
              </Notice>
            </div>
          )}
          {estimate?.reading && (
            <details className="panel mt-3 px-4 py-3" open>
              <summary className="cursor-pointer text-sm font-medium">How numbers and abbreviations will be read</summary>
              <p lang="km" className="mt-2 max-h-48 overflow-y-auto leading-relaxed whitespace-pre-wrap">
                {estimate.reading}
              </p>
            </details>
          )}
          {speakers.length > 0 && (
            <section className="mt-6">
              <h2 className="mb-2 font-semibold">Cast</h2>
              <ul className="panel divide-line divide-y">
                {speakers.map((name) => (
                  <li key={name} className="flex items-center gap-3 px-4 py-2">
                    <span className="min-w-0 flex-1 truncate font-medium">{name}</span>
                    <span className="text-muted text-sm">{find(draft.cast[name])?.name ?? "Main voice"}</span>
                    <Button size="sm" onClick={() => setChoosing(name)} aria-label={`Choose a voice for ${name}`}>
                      Choose
                    </Button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section className="mt-10">
            <h2 className="mb-3 text-lg font-semibold">Recent speech</h2>
            <JobList type="tts" empty="Speech you generate will show up here." />
          </section>
        </div>

        <section aria-label="Voice settings" className="space-y-5">
          <Field label="Language">
            {(id) => (
              <Select id={id} value={draft.language} onChange={(e) => set({ language: e.target.value, voice: "", cast: {}, style: "" })}>
                {Object.entries(LANGUAGES).map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <div>
            <p className="mb-1.5 text-sm font-medium">Voice</p>
            <button
              type="button"
              className="border-edge bg-panel hover:bg-sunk flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left"
              onClick={() => setChoosing("")}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{draft.voice ? (main?.name ?? "Choose a voice") : "Automatic"}</span>
                <span className="text-muted block truncate text-sm">
                  {main ? `${draft.voice ? "" : `${main.name}, `}${PROVIDERS[main.provider]}` : "Picked when you write a script"}
                </span>
              </span>
              <ChevronRight className="text-muted size-4" aria-hidden />
            </button>
            {main?.status === "experimental" && <p className="text-warn mt-1.5 text-sm">Experimental: listen before you publish.</p>}
            {main?.note && <p className="text-warn mt-1.5 text-sm">{main.note}</p>}
            {draft.voice && (
              <button type="button" className="text-accent mt-1.5 text-sm font-medium underline" onClick={() => set({ voice: "", style: "" })}>
                Choose automatically
              </button>
            )}
          </div>
          {!draft.voice && (
            <div className="grid grid-cols-2 gap-3">
              <Field label="Prefer">
                {(id) => (
                  <Select id={id} value={draft.preference} onChange={(e) => set({ preference: e.target.value })}>
                    <option value="balanced">Best result</option>
                    <option value="cost">Lowest cost</option>
                    <option value="privacy">On this server only</option>
                  </Select>
                )}
              </Field>
              <Field label="Gender">
                {(id) => (
                  <Select id={id} value={draft.gender} onChange={(e) => set({ gender: e.target.value })}>
                    <option value="">Any</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                  </Select>
                )}
              </Field>
            </div>
          )}
          {main && main.styles.length > 0 && (
            <Field label="Style">
              {(id) => (
                <Select id={id} value={draft.style} onChange={(e) => set({ style: e.target.value })}>
                  <option value="">Neutral</option>
                  {main.styles.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <Slider label="Speed" min={0.5} max={2} step={0.05} value={draft.speed} onChange={(speed) => set({ speed })} format={(v) => `${v.toFixed(2)}×`} />
          <Slider
            label="Pitch"
            min={-12}
            max={12}
            step={0.5}
            value={draft.pitch}
            onChange={(pitch) => set({ pitch })}
            format={(v) => (v === 0 ? "Normal" : `${v > 0 ? "+" : ""}${v} semitones`)}
          />
          <Slider label="Pause between passages" min={0} max={3} step={0.05} value={draft.pause} onChange={(pause) => set({ pause })} format={(v) => `${v.toFixed(2)} s`} />
          <Field label="File format">
            {(id) => (
              <Select id={id} value={draft.format} onChange={(e) => set({ format: e.target.value })}>
                {FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f.toUpperCase()}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <ProjectSelect value={draft.project} onChange={(project) => set({ project })} />
          <p className="text-muted text-sm">
            A word sounds wrong?{" "}
            <Link href="/settings#pronunciation" className="text-accent font-medium underline">
              Teach its pronunciation
            </Link>
          </p>
        </section>
      </div>
      <VoiceDialog
        open={choosing !== null}
        onClose={() => setChoosing(null)}
        lang={draft.language}
        onPick={(v) => (choosing ? set({ cast: { ...draft.cast, [choosing]: v.id } }) : set({ voice: v.id, style: "" }))}
      />
    </>
  );
}

