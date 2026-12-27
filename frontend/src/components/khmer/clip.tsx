"use client";

import { Mic, Square, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { refresh, upload } from "@/lib/api";
import { clock } from "@/lib/format";
import { decode } from "@/lib/khmer/audio";
import { useRecorder } from "../media-picker";
import { Button, Notice, toast } from "../ui";

/** A recording that lives in this page. It is not uploaded. */
export type Clip = { id: number; name: string; audio: AudioBuffer; /** Spoken by a model, which stays marked when it is saved. */ ai: boolean };
let made = 0;
export const clip = (name: string, audio: AudioBuffer, ai = false): Clip => ({ id: ++made, name, audio, ai });

export function save(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name.replace(/[\\/:*?"<>|]/g, "-");
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
}

/** Puts a sound made on this page into the media library, where the other tools can use it. */
export async function keep(wav: Blob, name: string, ai: boolean) {
  await upload(new File([wav], `${name}.wav`, { type: "audio/wav" }), { source: ai ? "tts" : "upload" }, () => {});
  await refresh("/media");
}

/** The address of a blob for as long as it is on screen. */
export function useBlobUrl(blob: Blob | null) {
  const url = useMemo(() => (blob ? URL.createObjectURL(blob) : undefined), [blob]);
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);
  return url;
}

export function ClipInput({ clip: current, onClip, onReading, disabled = false }: { clip: Clip | null; onClip: (c: Clip) => void; onReading?: (reading: boolean) => void; disabled?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState(false);
  async function open(file: File | undefined) {
    if (!file) return;
    setReading(true);
    onReading?.(true);
    try {
      onClip(clip(file.name.replace(/\.[^.]+$/, ""), await decode(await file.arrayBuffer())));
    } catch (e) {
      toast(e instanceof Error ? e.message : "This file can’t be read.", true);
    }
    setReading(false);
    onReading?.(false);
  }
  const recorder = useRecorder(open);
  return (
    <div className="border-edge bg-panel rounded-xl border-2 border-dashed px-4 py-5">
      <input
        ref={input}
        type="file"
        accept="audio/*,video/*"
        className="hidden"
        aria-label="Khmer audio file"
        onChange={(e) => {
          open(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 basis-48 break-words">
          {recorder.seconds !== null ? (
            <span role="timer" className="font-semibold tabular-nums">
              Recording {clock(recorder.seconds)}
            </span>
          ) : current ? (
            <>
              <span className="font-medium">{current.name}</span> <span className="text-muted text-sm">{clock(current.audio.duration)}</span>
            </>
          ) : (
            <span className="text-muted">Import a file or record yourself. The sound stays on this device.</span>
          )}
        </p>
        {recorder.seconds !== null ? (
          <Button kind="primary" onClick={recorder.stop}>
            <Square className="size-4 fill-current" aria-hidden /> Stop and use
          </Button>
        ) : (
          <>
            <Button onClick={() => input.current?.click()} busy={reading} disabled={disabled}>
              <Upload className="size-4" aria-hidden /> Import
            </Button>
            <Button onClick={recorder.start} disabled={disabled || reading}>
              <Mic className="size-4" aria-hidden /> Record
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

/** Where a result came from, and why it wasn't the cloud when that was asked for. */
export function MadeBy({ engine, attribution, note }: { engine: string; attribution: string; note: string }) {
  return (
    <div className="space-y-2">
      {note && <Notice>{note}</Notice>}
      <p className="text-muted text-sm" data-testid="made-by">
        Made with: {engine}
        {attribution && `. Credit “${attribution}” in the title when you publish this, and don’t use it commercially.`}
      </p>
    </div>
  );
}
