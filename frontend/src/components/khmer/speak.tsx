"use client";

import { Download, FolderPlus, Play, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { count } from "@/lib/format";
import { toWav } from "@/lib/khmer/audio";
import { type Made, speak } from "@/lib/khmer/engine";
import { attempt, Button, Field, Notice, toast } from "../ui";
import { type Clip, clip, keep, MadeBy, save, useBlobUrl } from "./clip";
import { chosen, type Engines } from "./engines";

const SAMPLE = "សួស្តី! នេះជាសំឡេងអានអត្ថបទភាសាខ្មែរ។";
const LIMIT = 20_000;

export function SpeakPanel({ engines, onEdit }: { engines: Engines; onEdit: (c: Clip) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"speak" | "preview" | "keep" | null>(null);
  const [done, setDone] = useState(0);
  const [problem, setProblem] = useState("");
  const [made, setMade] = useState<(Made & { audio: AudioBuffer; wav: Blob }) | null>(null);
  const player = useRef<HTMLAudioElement>(null);
  const preview = useRef<HTMLAudioElement>(null);
  const url = useBlobUrl(made?.wav ?? null);

  // What someone typed survives a reload or a closed tab.
  useEffect(() => setText(localStorage.getItem("khmer-text") ?? ""), []);
  const type = (t: string) => {
    setText(t);
    localStorage.setItem("khmer-text", t);
  };

  async function run(kind: "speak" | "preview") {
    setBusy(kind);
    setDone(0);
    setProblem("");
    try {
      const { result, ...by } = await speak(kind === "speak" ? text : SAMPLE, chosen(engines, "tts"), setDone);
      if (kind === "speak") setMade({ ...by, audio: result, wav: toWav(result) });
      else {
        if (by.note) toast(by.note);
        const a = preview.current;
        if (a) {
          if (a.src) URL.revokeObjectURL(a.src);
          a.src = URL.createObjectURL(toWav(result));
          await a.play().catch(() => toast("Press Preview voice again to hear it."));
        }
      }
    } catch (e) {
      // Stays on the page: the work can take minutes, and a passing message would be missed.
      setProblem(e instanceof Error ? e.message : "That didn’t work. Try again.");
    }
    setBusy(null);
  }

  const name = `Khmer speech${made?.attribution ? ` - ${made.attribution}` : ""}`;
  return (
    <div className="space-y-4">
      <Field label="Khmer text" hint={`${count(text.length)} of ${count(LIMIT)} characters. Numbers, dates and prices are read in Khmer words.`}>
        {(id) => <textarea id={id} lang="km" className="input min-h-44" maxLength={LIMIT} placeholder="សរសេរ ឬបិទភ្ជាប់អត្ថបទនៅទីនេះ" value={text} onChange={(e) => type(e.target.value)} />}
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button kind="primary" busy={busy === "speak"} disabled={!text.trim() || busy !== null} onClick={() => run("speak")}>
          Read aloud
        </Button>
        <Button busy={busy === "preview"} disabled={busy !== null} onClick={() => run("preview")}>
          <Play className="size-4" aria-hidden /> Preview voice
        </Button>
      </div>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {busy === "speak" && done > 0 && <progress className="w-full" value={done} aria-label="Reading aloud" />}
      <audio ref={preview} className="hidden" />
      {made && (
        <section aria-label="Khmer speech" className="panel space-y-3 p-4">
          <audio ref={player} controls src={url} className="w-full" />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => save(made.wav, `khmer-speech${made.attribution ? ` - ${made.attribution}` : ""}.wav`)}>
              <Download className="size-4" aria-hidden /> Download WAV
            </Button>
            <Button
              size="sm"
              busy={busy === "keep"}
              disabled={busy !== null}
              onClick={async () => {
                setBusy("keep");
                await attempt(() => keep(made.wav, name, true), "Saved to Media.");
                setBusy(null);
              }}
            >
              <FolderPlus className="size-4" aria-hidden /> Save to Media
            </Button>
            <Button size="sm" onClick={() => onEdit(clip(name, made.audio, true))}>
              <SlidersHorizontal className="size-4" aria-hidden /> Edit sound
            </Button>
          </div>
          <MadeBy {...made} />
        </section>
      )}
    </div>
  );
}
