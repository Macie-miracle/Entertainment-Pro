"use client";

import { Download, FileText, FolderPlus, Play, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { EFFECTS, type Edit, type EffectId, render, silence, toWav } from "@/lib/khmer/audio";
import { attempt, Button, IconButton, Select, Slider, toast } from "../ui";
import { type Clip, clip as newClip, ClipInput, keep, save, useBlobUrl } from "./clip";

const seconds = (n: number) => `${n.toFixed(1)} s`;
const percent = (n: number) => `${Math.round(n * 100)}%`;
const fresh = (c: Clip | null): Edit => ({ start: 0, end: c?.audio.duration ?? 0, volume: 1, effects: [] });

export function SoundPanel({ clip, onClip, onTranscribe }: { clip: Clip | null; onClip: (c: Clip) => void; onTranscribe: (c: Clip) => void }) {
  const [edit, setEdit] = useState<Edit>(() => fresh(clip));
  const [result, setResult] = useState<Blob | null>(null);
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [minutes, setMinutes] = useState(10);
  const key = useRef(0);
  const player = useRef<HTMLAudioElement>(null);
  const url = useBlobUrl(result);
  useEffect(() => {
    setEdit(fresh(clip));
    setResult(null);
  }, [clip?.id]);

  const change = (e: Partial<Edit>) => {
    setEdit((old) => ({ ...old, ...e }));
    setResult(null);
  };
  async function make<T>(then: (audio: AudioBuffer) => T | Promise<T>) {
    if (!clip) return;
    setBusy(true);
    try {
      await then(await render(clip.audio, edit));
    } catch {
      toast("The sound could not be made. Try a shorter part.", true);
    }
    setBusy(false);
  }

  const total = clip?.audio.duration ?? 0;
  const length = edit.end - edit.start;
  return (
    <div className="space-y-5">
      <ClipInput clip={clip} onClip={onClip} onReading={setReading} disabled={busy} />
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-muted text-sm">No recording? Make rain, wind or waves on their own:</p>
        <Select className="w-32" aria-label="Length" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
          {[1, 5, 10, 15, 30].map((m) => (
            <option key={m} value={m}>
              {m} min
            </option>
          ))}
        </Select>
        <Button disabled={busy || reading} onClick={() => onClip(newClip(`Sound, ${minutes} min`, silence(minutes * 60)))}>
          Start empty
        </Button>
      </div>
      {clip && (
        <>
          <Wave audio={clip.audio} start={edit.start} end={edit.end} />
          <div className="grid gap-x-6 gap-y-2 sm:grid-cols-3">
            <Slider label="Start" value={edit.start} min={0} max={total} step={0.05} format={seconds} onChange={(v) => change({ start: Math.min(v, edit.end - 0.1) })} />
            <Slider label="End" value={edit.end} min={0} max={total} step={0.05} format={seconds} onChange={(v) => change({ end: Math.max(v, edit.start + 0.1) })} />
            <Slider label="Volume" value={edit.volume} min={0} max={3} step={0.05} format={percent} onChange={(v) => change({ volume: v })} />
          </div>
          <section aria-label="Sound effects">
            <h2 className="mb-2 font-semibold">Add a sound effect</h2>
            <div className="flex flex-wrap gap-2">
              {Object.entries(EFFECTS).map(([id, e]) => (
                <Button key={id} size="sm" onClick={() => change({ effects: [...edit.effects, { key: ++key.current, id: id as EffectId, at: 0, volume: 0.5 }] })}>
                  <span lang="km">{e.km}</span> <span className="text-muted">({e.en})</span>
                </Button>
              ))}
            </div>
            <ul className="mt-3 space-y-2">
              {edit.effects.map((x) => {
                const set = (v: Partial<typeof x>) => change({ effects: edit.effects.map((y) => (y.key === x.key ? { ...y, ...v } : y)) });
                return (
                  <li key={x.key} className="panel grid items-center gap-x-4 gap-y-1 p-3 sm:grid-cols-[10rem_1fr_1fr_auto]">
                    <span lang="km" className="font-medium">
                      {EFFECTS[x.id].km}
                    </span>
                    <Slider label="Starts at" value={Math.min(x.at, length)} min={0} max={length} step={0.05} format={seconds} onChange={(at) => set({ at })} />
                    <Slider label="Effect volume" value={x.volume} min={0} max={1.5} step={0.05} format={percent} onChange={(volume) => set({ volume })} />
                    <IconButton label={`Remove ${EFFECTS[x.id].en}`} onClick={() => change({ effects: edit.effects.filter((y) => y.key !== x.key) })}>
                      <X className="size-4" />
                    </IconButton>
                  </li>
                );
              })}
            </ul>
          </section>
          <div className="flex flex-wrap gap-2">
            <Button
              kind="primary"
              busy={busy}
              disabled={reading}
              onClick={() =>
                make((a) => {
                  setResult(toWav(a));
                  setTimeout(() => player.current?.play().catch(() => {}), 100);
                })
              }
            >
              <Play className="size-4" aria-hidden /> Listen
            </Button>
            <Button disabled={busy || reading} onClick={() => make((a) => save(toWav(a), `${clip.name} edited.wav`))}>
              <Download className="size-4" aria-hidden /> Download WAV
            </Button>
            <Button disabled={busy || reading} onClick={() => make((a) => attempt(() => keep(toWav(a), `${clip.name} edited`, clip.ai), "Saved to Media."))}>
              <FolderPlus className="size-4" aria-hidden /> Save to Media
            </Button>
            <Button disabled={busy || reading} onClick={() => make((a) => onTranscribe(newClip(`${clip.name} edited`, a, clip.ai)))}>
              <FileText className="size-4" aria-hidden /> Transcribe this
            </Button>
          </div>
          {result && <audio ref={player} controls src={url} aria-label="Edited sound" className="w-full" />}
        </>
      )}
    </div>
  );
}

const BARS = 160;
/** The whole recording, with what is cut away shown faintly. */
function Wave({ audio, start, end }: { audio: AudioBuffer; start: number; end: number }) {
  const bars = useMemo(() => {
    const d = audio.getChannelData(0);
    const size = Math.max(1, Math.floor(d.length / BARS));
    const peaks = Array.from({ length: BARS }, (_, i) => {
      let top = 0;
      for (let j = i * size; j < Math.min(d.length, (i + 1) * size); j += 8) top = Math.max(top, Math.abs(d[j] as number));
      return top;
    });
    const most = Math.max(...peaks, 0.01);
    return peaks.map((p) => p / most);
  }, [audio]);
  return (
    <svg viewBox={`0 0 ${BARS * 4} 80`} preserveAspectRatio="none" className="h-20 w-full" aria-hidden>
      {bars.map((h, i) => {
        const t = ((i + 0.5) / BARS) * audio.duration;
        const height = Math.max(2, h * 78);
        return <rect key={i} x={i * 4} y={40 - height / 2} width={2.4} height={height} rx={1} fill={t >= start && t <= end ? "var(--accent)" : "var(--wave)"} />;
      })}
    </svg>
  );
}
