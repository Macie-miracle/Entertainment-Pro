"use client";

import { FileAudio, FileText, FolderOpen, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";
import { type MediaPage, type Project, type TranscriptSummary, useApi } from "@/lib/api";
import { usePlayer } from "./player";
import { NAV } from "./shell";
import { Dialog } from "./ui";

type Hit = { key: string; label: string; kind: string; icon: LucideIcon; go: () => void };

export function SearchDialog({ open, onClose, admin }: { open: boolean; onClose: () => void; admin: boolean }) {
  return (
    <Dialog title="Search" open={open} onClose={onClose}>
      <Results onClose={onClose} admin={admin} />
    </Dialog>
  );
}

function Results({ onClose, admin }: { onClose: () => void; admin: boolean }) {
  const router = useRouter();
  const player = usePlayer();
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState(0);
  const q = useDeferredValue(text.trim());
  const { data: media } = useApi<MediaPage>(q ? `/media?limit=6&q=${encodeURIComponent(q)}` : null, { keepPreviousData: true });
  const { data: projects } = useApi<Project[]>("/projects");
  const { data: transcripts } = useApi<TranscriptSummary[]>("/transcripts");

  const matches = (s: string) => s.toLowerCase().includes(q.toLowerCase());
  const page = (href: string) => () => router.push(href);
  const hits: Hit[] = [
    ...NAV.flatMap((g) => g.items)
      .filter((i) => (admin || !i.admin) && matches(i.label))
      .map((i) => ({ key: i.href, label: i.label, kind: "Page", icon: i.icon, go: page(i.href) })),
    ...(q ? (projects ?? []).filter((p) => matches(p.name)).slice(0, 5) : []).map((p) => ({
      key: p.id, label: p.name, kind: "Project", icon: FolderOpen, go: page(`/projects/${p.id}`),
    })),
    ...(q ? (transcripts ?? []).filter((t) => matches(t.title)).slice(0, 5) : []).map((t) => ({
      key: t.id, label: t.title, kind: "Transcript", icon: FileText, go: page(`/transcripts/${t.id}`),
    })),
    ...(q ? (media?.items ?? []) : []).map((m) => ({
      key: m.id, label: m.name, kind: "Play", icon: FileAudio,
      go: () => player.toggle({ id: m.id, name: m.name, duration: m.duration_seconds }),
    })),
  ];
  const at = Math.min(chosen, hits.length - 1);
  const pick = (h: Hit | undefined) => {
    if (!h) return;
    onClose();
    h.go();
  };

  return (
    <>
      <input
        autoFocus
        className="input"
        role="combobox"
        aria-expanded
        aria-controls="search-results"
        aria-activedescendant={hits[at] ? `hit-${hits[at].key}` : undefined}
        aria-label="Search pages, projects, transcripts and media"
        placeholder="Pages, projects, transcripts and media"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setChosen(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setChosen((at + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % Math.max(1, hits.length));
          }
          if (e.key === "Enter") pick(hits[at]);
        }}
      />
      <ul id="search-results" role="listbox" aria-label="Results" className="mt-3 max-h-[50dvh] overflow-y-auto">
        {hits.map((h, i) => (
          <li
            key={h.key}
            id={`hit-${h.key}`}
            role="option"
            aria-selected={i === at}
            className={`flex min-h-10 cursor-pointer items-center gap-3 rounded-lg px-3 ${i === at ? "bg-sunk" : ""}`}
            onPointerMove={() => setChosen(i)}
            onClick={() => pick(h)}
          >
            <h.icon className="text-muted size-4 shrink-0" aria-hidden />
            <span className="min-w-0 flex-1 truncate">{h.label}</span>
            <span className="text-muted text-sm">{h.kind}</span>
          </li>
        ))}
      </ul>
      {hits.length === 0 && <p className="text-muted px-3 py-4">Nothing matches “{q}”.</p>}
    </>
  );
}
