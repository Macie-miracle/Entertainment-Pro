"use client";

import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { use, useEffect, useRef, useState } from "react";
import { Menu } from "@/components/jobs";
import { PlayButton, usePlayer } from "@/components/player";
import { attempt, Confirm, IconButton, Loading, PageTitle } from "@/components/ui";
import { api, exportUrl, type Media, refresh, type Segment, type Transcript, useApi } from "@/lib/api";
import { clock, language, PROVIDERS } from "@/lib/format";

export default function TranscriptPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  // Never reloaded while open: that would overwrite what is being typed.
  const { data, error } = useApi<Transcript>(`/transcripts/${id}`, {
    revalidateOnFocus: false,
    revalidateOnReconnect: false,
    revalidateIfStale: true,
  });
  const { data: media } = useApi<Media>(data?.media_id ? `/media/${data.media_id}` : null);
  if (!data) return <Loading error={error} />;
  return <Editor key={id} transcript={data} media={media} />;
}

function Editor({ transcript, media }: { transcript: Transcript; media?: Media }) {
  const router = useRouter();
  const player = usePlayer();
  const [title, setTitle] = useState(transcript.title);
  const [segments, setSegments] = useState(transcript.segments);
  const [state, setState] = useState<"saved" | "saving" | "failed">("saved");
  const pending = useRef<{ title?: string; segments?: Segment[] }>({});
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const saving = useRef(false);
  const track = media && { id: media.id, name: media.name, duration: media.duration_seconds };

  // One save at a time, so an older version can never land after a newer one.
  const save = useRef(async () => {});
  save.current = async () => {
    clearTimeout(timer.current);
    if (saving.current) return; // the running save picks up anything typed meanwhile
    saving.current = true;
    while (Object.keys(pending.current).length > 0) {
      const change = pending.current;
      pending.current = {};
      setState("saving");
      try {
        await api(`/transcripts/${transcript.id}`, "PATCH", change);
        setState("saved");
      } catch {
        pending.current = { ...change, ...pending.current };
        setState("failed");
        timer.current = setTimeout(() => save.current(), 5000);
        break;
      }
    }
    saving.current = false;
  };
  const edit = (change: { title?: string; segments?: Segment[] }) => {
    pending.current = { ...pending.current, ...change };
    setState("saving");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => save.current(), 700);
  };
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => Object.keys(pending.current).length > 0 && e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => {
      removeEventListener("beforeunload", warn);
      save.current().then(() => refresh("/transcripts"));
    };
  }, []);

  const setText = (i: number, text: string) => {
    const next = segments.map((s, n) => (n === i ? { ...s, text } : s));
    setSegments(next);
    edit({ segments: next });
  };
  const here = track && player.track?.id === track.id ? segments.findIndex((s) => player.time >= s.start && player.time < s.end) : -1;

  return (
    <>
      <PageTitle
        title={title || "Untitled"}
        actions={
          <>
            <Menu
              label="Export transcript"
              text="Export"
              items={[
                ["Text (TXT)", "txt"],
                ["Word (DOCX)", "docx"],
                ["Subtitles (SRT)", "srt"],
                ["Subtitles (VTT)", "vtt"],
                ["Spreadsheet (CSV)", "csv"],
                ["Data (JSON)", "json"],
              ].map(([label = "", f = ""]) => ({ label, href: exportUrl(transcript.id, f) }))}
            />
            <Confirm
              title="Delete this transcript?"
              body="The recording stays in your media library. The transcript can't be brought back."
              action="Delete transcript"
              onConfirm={async () => {
                pending.current = {};
                await api(`/transcripts/${transcript.id}`, "DELETE");
                await refresh("/transcripts?", "/projects");
                router.push("/transcribe");
              }}
              trigger={(open) => (
                <IconButton label="Delete transcript" onClick={open}>
                  <Trash2 className="size-5" />
                </IconButton>
              )}
            />
          </>
        }
      >
        {language(transcript.language)}, transcribed with {transcript.provider === "local" ? "this server" : PROVIDERS[transcript.provider]}
      </PageTitle>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          className="input max-w-md"
          aria-label="Title"
          maxLength={160}
          value={title}
          onChange={(e) => {
            setTitle(e.target.value);
            if (e.target.value.trim()) edit({ title: e.target.value });
          }}
        />
        <p className="text-muted text-sm" role="status">
          {{ saved: "All changes saved", saving: "Saving", failed: "Not saved yet. Trying again." }[state]}
        </p>
      </div>
      <div className="panel">
        {track && (
          <div className="border-line flex items-center gap-2 border-b px-2 py-1.5 text-sm">
            <PlayButton track={track} />
            <span className="truncate">{track.name}</span>
          </div>
        )}
        <ol className="p-2">
          {segments.map((s, i) => (
            <li key={`${s.start}-${i}`} className={`flex gap-3 rounded-lg px-2 py-1 ${i === here ? "bg-accent-soft" : ""}`}>
              <button
                type="button"
                disabled={!track}
                className="text-accent h-9 w-14 shrink-0 text-left text-sm underline-offset-2 enabled:hover:underline"
                aria-label={`Play from ${clock(s.start)}`}
                onClick={() => track && player.seek(track, s.start)}
              >
                {clock(s.start)}
              </button>
              <div className="min-w-0 flex-1">
                {s.speaker && <p className="text-muted pt-1 text-sm font-medium">{s.speaker}</p>}
                <textarea
                  aria-label={`Text at ${clock(s.start)}`}
                  lang={transcript.language}
                  dir="auto"
                  rows={1}
                  className="field-sizing-content focus:bg-sunk block w-full resize-none rounded-md bg-transparent px-2 py-1.5 outline-none"
                  value={s.text}
                  onChange={(e) => setText(i, e.target.value)}
                />
              </div>
            </li>
          ))}
        </ol>
      </div>
    </>
  );
}
