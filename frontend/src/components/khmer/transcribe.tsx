"use client";

import { Download, SlidersHorizontal, Square } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { clock } from "@/lib/format";
import { toWav } from "@/lib/khmer/audio";
import { type Made, transcribe } from "@/lib/khmer/engine";
import { type Line, toSrt, toTxt } from "@/lib/khmer/subtitles";
import { Button, Notice } from "../ui";
import { type Clip, ClipInput, MadeBy, save, useBlobUrl } from "./clip";
import { chosen, type Engines } from "./engines";

export function TranscribePanel({ engines, clip, onClip, onEdit }: { engines: Engines; clip: Clip | null; onClip: (c: Clip) => void; onEdit: (c: Clip) => void }) {
  const [lines, setLines] = useState<Line[]>([]);
  const [made, setMade] = useState<Made | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(0);
  const [problem, setProblem] = useState("");
  // While another file is being opened, the one on screen is about to be replaced.
  const [reading, setReading] = useState(false);
  const stop = useRef(false);
  const audio = useRef<HTMLAudioElement>(null);
  const sound = useMemo(() => (clip ? toWav(clip.audio) : null), [clip]);
  const url = useBlobUrl(sound);
  useEffect(() => {
    // Another recording: its old text would be wrong, and work on it is no longer needed.
    stop.current = true;
    setLines([]);
    setMade(null);
    setProblem("");
  }, [clip?.id]);

  async function run() {
    if (!clip) return;
    setBusy(true);
    setDone(0);
    setProblem("");
    setMade(null);
    stop.current = false;
    try {
      const { result, ...by } = await transcribe(
        clip.audio,
        chosen(engines, "stt"),
        (l, d) => {
          setLines(l);
          setDone(d);
        },
        () => stop.current,
      );
      if (result.length) setMade(by);
    } catch (e) {
      // Stays on the page: the work can take minutes, and a passing message would be missed.
      setProblem(e instanceof Error ? e.message : "That didn’t work. Try again.");
    }
    setBusy(false);
  }
  const base = clip?.name ?? "khmer";

  return (
    <div className="space-y-4">
      <ClipInput clip={clip} onClip={onClip} onReading={setReading} disabled={busy} />
      {clip && (
        <>
          <audio ref={audio} controls src={url} className="w-full" />
          <div className="flex flex-wrap gap-2">
            <Button kind="primary" busy={busy} disabled={reading} onClick={run}>
              Transcribe Khmer
            </Button>
            {busy ? (
              <Button onClick={() => (stop.current = true)}>
                <Square className="size-4 fill-current" aria-hidden /> Stop
              </Button>
            ) : (
              <Button onClick={() => onEdit(clip)}>
                <SlidersHorizontal className="size-4" aria-hidden /> Edit sound
              </Button>
            )}
          </div>
        </>
      )}
      {problem && <Notice tone="bad">{problem}</Notice>}
      {busy && <progress className="w-full" value={done} aria-label="Transcribing" />}
      {lines.length > 0 && (
        <section aria-label="Khmer transcript" className="space-y-3">
          <ol className="panel divide-line divide-y">
            {lines.map((l, i) => (
              <li key={l.start} className="flex gap-3 p-3">
                <button
                  type="button"
                  className="text-accent h-9 shrink-0 text-sm font-medium tabular-nums"
                  aria-label={`Play from ${clock(l.start)}`}
                  onClick={() => {
                    if (!audio.current) return;
                    audio.current.currentTime = l.start;
                    audio.current.play();
                  }}
                >
                  {clock(l.start)}
                </button>
                <textarea
                  lang="km"
                  rows={Math.max(1, Math.ceil(l.text.length / 60))}
                  className="input resize-y"
                  aria-label={`Text at ${clock(l.start)}`}
                  value={l.text}
                  disabled={busy}
                  onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
                />
              </li>
            ))}
          </ol>
          {!busy && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => save(new Blob([toTxt(lines)], { type: "text/plain;charset=utf-8" }), `${base}.txt`)}>
                <Download className="size-4" aria-hidden /> Text (TXT)
              </Button>
              <Button size="sm" onClick={() => save(new Blob([toSrt(lines)], { type: "application/x-subrip;charset=utf-8" }), `${base}.srt`)}>
                <Download className="size-4" aria-hidden /> Subtitles (SRT)
              </Button>
            </div>
          )}
          {made && <MadeBy {...made} />}
          <p className="text-muted text-sm">Check every line before you use it. The free model on this device gets words wrong, most often numbers, names and English.</p>
        </section>
      )}
    </div>
  );
}
