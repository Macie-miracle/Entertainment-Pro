"use client";

import { Download, FileText } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { api, downloadUrl, type Job, refresh, useApi } from "@/lib/api";
import { FORMATS, KINDS, language, when } from "@/lib/format";
import { PlayButton, WatchButton } from "./player";
import { attempt, Badge, Button, buttonClass, Loading, Notice } from "./ui";

const isActive = (j: Job) => j.status === "queued" || j.status === "running";

/** One job, checked every second until it ends. */
export function useJob(id: string | null) {
  const { data } = useApi<Job>(id && `/jobs/${id}`, { refreshInterval: (j) => (!j || isActive(j) ? 1000 : 0) });
  return data;
}

export function JobProgress({ job }: { job: Job | undefined }) {
  if (job?.status === "failed") return <Notice tone="bad">{job.error}</Notice>;
  if (job && !isActive(job)) return null;
  return (
    <div role="status">
      <progress className="h-1.5 w-full max-w-sm" value={job?.status === "running" ? job.progress : 0} aria-label="Progress" />
      <p className="text-muted text-sm">{job?.stage ?? "Starting"}</p>
    </div>
  );
}

/** Recent jobs of one type, or all of them. Checks for progress only while something is running. */
export function JobList({ type, limit = 8, empty }: { type?: Job["type"]; limit?: number; empty: string }) {
  const { data, error } = useApi<Job[]>(`/jobs?limit=${limit}${type ? `&type=${type}` : ""}`, {
    refreshInterval: (jobs) => (jobs?.some(isActive) ? 1000 : 0),
  });
  const running = useRef(0);
  const active = data?.filter(isActive).length ?? 0;
  useEffect(() => {
    // Something finished, so whatever it produced should appear everywhere else.
    if (active < running.current) refresh("/media", "/transcripts", "/usage", "/projects");
    running.current = active;
  }, [active]);

  if (!data) return <Loading error={error} />;
  if (data.length === 0) return <p className="text-muted">{empty}</p>;
  return (
    <ul className="panel divide-line divide-y">
      {data.map((j) => (
        <JobRow key={j.id} job={j} showKind={!type} />
      ))}
    </ul>
  );
}

function detail(j: Job): string {
  const parts = [when(j.created_at)];
  if (j.result?.voices) parts.push(j.result.voices.map((v) => v.name).join(", "));
  if (j.type === "stt" && j.result?.language) parts.push(language(j.result.language));
  return parts.join(" · ");
}

function JobRow({ job, showKind }: { job: Job; showKind: boolean }) {
  const { result } = job;
  const duration = result?.duration_seconds ?? result?.after?.duration_seconds ?? 0;
  const Open = job.type === "video" ? WatchButton : PlayButton;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5" aria-busy={isActive(job)}>
      {result?.media_id && <Open track={{ id: result.media_id, name: job.title, duration }} />}
      {result?.transcript_id && <FileText className="text-muted mx-2.5 size-5" aria-hidden />}
      <div className="min-w-0 flex-1 basis-48">
        <p className="truncate font-medium">{job.title}</p>
        {isActive(job) ? (
          <div className="mt-1.5" role="status">
            <progress className="h-1.5 w-full max-w-sm" value={job.status === "running" ? job.progress : 0} aria-label="Progress" />
            <p className="text-muted text-sm">{job.stage}</p>
          </div>
        ) : job.status === "failed" ? (
          <p className="text-bad text-sm">{job.error}</p>
        ) : (
          <p className="text-muted truncate text-sm">
            {showKind && `${KINDS[job.type]} · `}
            {detail(job)}
          </p>
        )}
      </div>
      {job.status === "canceled" && <Badge>Canceled</Badge>}
      {isActive(job) && (
        <Button size="sm" onClick={() => attempt(async () => (await api(`/jobs/${job.id}/cancel`, "POST"), refresh("/jobs")))}>
          Cancel
        </Button>
      )}
      {result?.transcript_id && (
        <Link href={`/transcripts/${result.transcript_id}`} className={buttonClass("plain", "sm")}>
          Open transcript
        </Link>
      )}
      {result?.media_id && <DownloadMenu id={result.media_id} name={job.title} video={job.type === "video"} />}
    </li>
  );
}

export function DownloadMenu({ id, name, video = false }: { id: string; name: string; video?: boolean }) {
  const sounds = FORMATS.map((f) => ({ label: video ? `${f.toUpperCase()}, sound only` : f.toUpperCase(), href: downloadUrl(id, f) }));
  return <Menu label={`Download ${name}`} items={video ? [{ label: "MP4 video", href: downloadUrl(id) }, ...sounds] : sounds} />;
}

/** A download button that opens a short list of formats. */
export function Menu({ label, text, items }: { label: string; text?: string; items: { label: string; href: string }[] }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (e: Event) => {
      const outside = e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node);
      if (outside && ref.current?.open) ref.current.open = false;
    };
    addEventListener("pointerdown", close);
    addEventListener("keydown", close);
    return () => {
      removeEventListener("pointerdown", close);
      removeEventListener("keydown", close);
    };
  }, []);
  return (
    <details ref={ref} className="relative">
      <summary aria-label={label} title={label} className={`${text ? buttonClass("plain") : buttonClass("quiet", "icon")} list-none [&::-webkit-details-marker]:hidden`}>
        <Download className="size-5" aria-hidden /> {text}
      </summary>
      <ul className="panel absolute right-0 z-20 mt-1 min-w-32 p-1 shadow-lg">
        {items.map((i) => (
          <li key={i.label}>
            <a href={i.href} download className="hover:bg-sunk block rounded-md px-3 py-2 text-sm" onClick={() => ref.current && (ref.current.open = false)}>
              {i.label}
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}
