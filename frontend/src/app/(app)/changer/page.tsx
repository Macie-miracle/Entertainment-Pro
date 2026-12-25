"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { JobList } from "@/components/jobs";
import { MediaPicker } from "@/components/media-picker";
import { attempt, Button, Field, Notice, PageTitle, Select, Slider } from "@/components/ui";
import { VoiceDialog } from "@/components/voices";
import { ApiError, api, type Media, refresh, useApi, type Voice, type VoiceList } from "@/lib/api";
import { FORMATS, forPrice, PROVIDERS } from "@/lib/format";

const EFFECTS: [string, string][] = [
  ["deeper", "Deeper"],
  ["higher", "Higher"],
  ["giant", "Giant"],
  ["cartoon", "Cartoon"],
  ["robot", "Robot"],
  ["phone", "Telephone"],
  ["hall", "Large hall"],
];
const isEleven = (v: Voice) => v.provider === "elevenlabs";

export default function ChangerPage() {
  const { data: voices } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  const [media, setMedia] = useState<Media | null>(null);
  const [mode, setMode] = useState<"effect" | "voice">("effect");
  const [effect, setEffect] = useState("deeper");
  const [pitch, setPitch] = useState(0);
  const [voice, setVoice] = useState<Voice | null>(null);
  const [accent, setAccent] = useState(0);
  const [noise, setNoise] = useState(false);
  const [format, setFormat] = useState("mp3");
  const [cost, setCost] = useState<number | null>(null);
  const [problem, setProblem] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [busy, setBusy] = useState(false);
  const available = voices?.voices.some(isEleven);

  const change = mode === "voice" ? { voice_id: voice?.id, accent_strength: accent, remove_noise: noise } : { effect: effect || null, pitch };
  const ready = media !== null && (mode === "voice" ? voice !== null : effect !== "" || pitch !== 0);
  const plan = ready ? JSON.stringify({ media_id: media.id, ...change }) : "";
  useEffect(() => {
    // An old price must never be the one that gets approved.
    setCost(null);
    setProblem("");
    if (!plan) return;
    let stale = false;
    api<{ cost_usd: number }>("/voice-changer/estimate", "POST", JSON.parse(plan)).then(
      (e) => !stale && setCost(e.cost_usd),
      (e) => !stale && setProblem(e instanceof ApiError ? e.message : "The price can't be checked right now."),
    );
    return () => {
      stale = true;
    };
  }, [plan]);

  return (
    <>
      <PageTitle title="Voice changer">Keep the words and the feeling, change the voice. Your original stays untouched.</PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0 space-y-4">
          <MediaPicker value={media} onChange={setMedia} />
          {problem && <Notice tone="bad">{problem}</Notice>}
          <Button
            kind="primary"
            busy={busy}
            disabled={cost === null}
            onClick={async () => {
              setBusy(true);
              await attempt(async () => {
                await api("/voice-changer", "POST", { ...JSON.parse(plan), format, approved_cost_usd: cost });
                await refresh("/jobs?");
              }, "The voice is being changed.");
              setBusy(false);
            }}
          >
            {cost ? `Change voice ${forPrice(cost)}` : "Change voice"}
          </Button>
        </div>
        <section aria-label="Voice settings" className="space-y-5">
          <Field label="Change it with">
            {(id) => (
              <Select id={id} value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
                <option value="effect">An effect, on this server</option>
                <option value="voice">Another voice, with ElevenLabs</option>
              </Select>
            )}
          </Field>
          {mode === "effect" ? (
            <>
              <Field label="Effect">
                {(id) => (
                  <Select id={id} value={effect} onChange={(e) => setEffect(e.target.value)}>
                    <option value="">None, only pitch</option>
                    {EFFECTS.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <Slider
                label="Pitch"
                min={-12}
                max={12}
                step={0.5}
                value={pitch}
                onChange={setPitch}
                format={(v) => (v === 0 ? "Normal" : `${v > 0 ? "+" : ""}${v} semitones`)}
              />
            </>
          ) : voices && !available ? (
            <Notice>
              Speaking in another voice runs on ElevenLabs.{" "}
              <Link href="/models" className="text-accent font-medium underline">
                Connect it in the Model center
              </Link>
            </Notice>
          ) : (
            <>
              <div>
                <p className="mb-1.5 text-sm font-medium">Voice</p>
                <button
                  type="button"
                  className="border-edge bg-panel hover:bg-sunk flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left"
                  onClick={() => setChoosing(true)}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{voice?.name ?? "Choose a voice"}</span>
                    <span className="text-muted block text-sm">{PROVIDERS.elevenlabs}</span>
                  </span>
                  <ChevronRight className="text-muted size-4" aria-hidden />
                </button>
                <p className="text-muted mt-1.5 text-sm">ElevenLabs doesn&apos;t say whether this works well for Khmer. Try a short recording first.</p>
              </div>
              <Slider
                label="Accent"
                min={0}
                max={1}
                step={0.1}
                value={accent}
                onChange={setAccent}
                format={(v) => (v === 0 ? "The speaker's own" : v === 1 ? "The new voice's" : `${Math.round(v * 100)}% of the new voice's`)}
              />
              <label className="flex items-center gap-3">
                <input type="checkbox" className="size-4" checked={noise} onChange={(e) => setNoise(e.target.checked)} /> Remove background noise first
              </label>
            </>
          )}
          <Field label="File format">
            {(id) => (
              <Select id={id} value={format} onChange={(e) => setFormat(e.target.value)}>
                {FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f.toUpperCase()}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </section>
      </div>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Recent changes</h2>
        <JobList type="change" empty="Recordings you change will show up here." />
      </section>
      <VoiceDialog open={choosing} onClose={() => setChoosing(false)} only={isEleven} onPick={setVoice} />
    </>
  );
}
