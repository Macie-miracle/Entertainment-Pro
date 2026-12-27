"use client";

import { FileAudio, Mic, Square, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ApiError, type Media, type MediaPage, refresh, upload, useApi } from "@/lib/api";
import { bytes, clock } from "@/lib/format";
import { PlayButton } from "./player";
import { Button, Dialog, Loading, toast } from "./ui";

/** Record with the microphone. Hands over a finished file. */
export function useRecorder(onDone: (f: File) => void) {
  const recorder = useRef<MediaRecorder | null>(null);
  const [seconds, setSeconds] = useState<number | null>(null);

  useEffect(() => {
    if (seconds === null) return;
    const t = setInterval(() => setSeconds((s) => (s ?? 0) + 1), 1000);
    return () => clearInterval(t);
  }, [seconds === null]);
  // Leaving the page turns the microphone off and drops what was recorded.
  useEffect(
    () => () => {
      const r = recorder.current;
      if (r) {
        r.onstop = null;
        for (const t of r.stream.getTracks()) t.stop();
      }
    },
    [],
  );

  return {
    seconds,
    stop: () => recorder.current?.stop(),
    start: async () => {
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch {
        toast("The microphone isn't available. Allow it in your browser's site settings and try again.", true);
        return;
      }
      const r = new MediaRecorder(stream);
      const parts: Blob[] = [];
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = () => {
        for (const t of stream.getTracks()) t.stop();
        recorder.current = null;
        setSeconds(null);
        const type = r.mimeType.split(";")[0] ?? "audio/webm";
        const name = `Recording ${new Date().toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}`;
        onDone(new File(parts, `${name}.${type.endsWith("mp4") ? "m4a" : "webm"}`, { type }));
      };
      recorder.current = r;
      r.start(1000);
      setSeconds(0);
    },
  };
}

export function MediaPicker({
  value,
  onChange,
  projectId,
  library = true,
  recordOnly = false,
}: {
  value: Media | null;
  onChange: (m: Media | null) => void;
  projectId?: string;
  /** Offer files that are already in the library. */
  library?: boolean;
  /** Only a recording made right now will do. */
  recordOnly?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [over, setOver] = useState(false);
  const [browsing, setBrowsing] = useState(false);

  async function send(file: File | undefined, source: "upload" | "recording") {
    if (!file) return;
    setProgress(0);
    try {
      const media = await upload(file, { source, ...(projectId ? { project_id: projectId } : {}) }, setProgress);
      onChange(media);
      refresh("/media", "/projects");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "The upload didn't work. Try again.", true);
    }
    setProgress(null);
  }
  const recorder = useRecorder((f) => send(f, "recording"));

  if (value)
    return (
      <div className="panel flex items-center gap-3 p-3">
        <PlayButton track={{ id: value.id, name: value.name, duration: value.duration_seconds }} />
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">{value.name}</p>
          <p className="text-muted text-sm">
            {clock(value.duration_seconds)}, {bytes(value.size_bytes)}
          </p>
        </div>
        <Button size="sm" onClick={() => onChange(null)}>
          Change file
        </Button>
      </div>
    );

  return (
    <div
      className={`rounded-xl border-2 border-dashed px-5 py-8 text-center ${over ? "border-accent bg-accent-soft" : "border-edge bg-panel"}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (progress === null && recorder.seconds === null && !recordOnly) send(e.dataTransfer.files[0], "upload");
      }}
    >
      <input
        ref={input}
        type="file"
        accept="audio/*,video/*"
        className="hidden"
        aria-label="Audio or video file"
        onChange={(e) => {
          send(e.target.files?.[0], "upload");
          e.target.value = "";
        }}
      />
      {progress !== null ? (
        <div role="status" className="mx-auto max-w-xs">
          <p className="mb-3 font-medium">{progress < 1 ? "Uploading" : "Checking the file"}</p>
          <progress className="w-full" value={progress} aria-label="Upload progress" />
        </div>
      ) : recorder.seconds !== null ? (
        <>
          <p className="text-3xl font-semibold tabular-nums" role="timer">
            {clock(recorder.seconds)}
          </p>
          <p className="text-muted mt-1 mb-4">Recording from your microphone</p>
          <Button kind="primary" onClick={recorder.stop}>
            <Square className="size-4 fill-current" aria-hidden /> Stop and use
          </Button>
        </>
      ) : (
        <>
          {!recordOnly && (
            <>
              <p className="font-medium">Drop an audio or video file here</p>
              <p className="text-muted mt-1 mb-4 text-sm">Up to 200 MB</p>
            </>
          )}
          <div className="flex flex-wrap justify-center gap-2">
            {!recordOnly && (
              <Button onClick={() => input.current?.click()}>
                <Upload className="size-4" aria-hidden /> Upload
              </Button>
            )}
            <Button onClick={recorder.start}>
              <Mic className="size-4" aria-hidden /> Record
            </Button>
            {library && !recordOnly && (
              <Button onClick={() => setBrowsing(true)}>
                <FileAudio className="size-4" aria-hidden /> From library
              </Button>
            )}
          </div>
        </>
      )}
      <Dialog title="Choose from your library" open={browsing} onClose={() => setBrowsing(false)}>
        <Library
          onPick={(m) => {
            setBrowsing(false);
            onChange(m);
          }}
        />
      </Dialog>
    </div>
  );
}

function Library({ onPick }: { onPick: (m: Media) => void }) {
  const [q, setQ] = useState("");
  const { data, error } = useApi<MediaPage>(`/media?limit=50&q=${encodeURIComponent(q)}`, { keepPreviousData: true });
  return (
    <div className="text-left">
      <input className="input" placeholder="File name" aria-label="Search by file name" value={q} onChange={(e) => setQ(e.target.value)} />
      {!data ? (
        <Loading error={error} />
      ) : (
        <ul className="mt-3 max-h-[50dvh] overflow-y-auto">
          {data.items.map((m) => (
            <li key={m.id}>
              <button type="button" className="hover:bg-sunk flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left" onClick={() => onPick(m)}>
                <span className="min-w-0 flex-1 truncate">{m.name}</span>
                <span className="text-muted text-sm tabular-nums">{clock(m.duration_seconds)}</span>
              </button>
            </li>
          ))}
          {data.items.length === 0 && <li className="text-muted px-3 py-4">{q ? "No file matches." : "Your library is empty."}</li>}
        </ul>
      )}
    </div>
  );
}
