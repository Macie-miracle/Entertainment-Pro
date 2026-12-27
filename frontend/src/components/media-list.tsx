"use client";

import { Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, type Media, type Project, refresh, useApi } from "@/lib/api";
import { bytes, clock, SOURCES, when } from "@/lib/format";
import { DownloadMenu } from "./jobs";
import { PlayButton, WatchButton } from "./player";
import { attempt, Badge, Button, Confirm, Dialog, Field, IconButton, Select } from "./ui";

export function MediaList({ items }: { items: Media[] }) {
  const [editing, setEditing] = useState<Media | null>(null);
  return (
    <>
      <ul className="panel divide-line divide-y">
        {items.map((m) => {
          const Open = m.source === "video" ? WatchButton : PlayButton;
          return (
            <li key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <Open track={{ id: m.id, name: m.name, duration: m.duration_seconds }} />
              <div className="min-w-0 flex-1 basis-48">
                <p className="truncate font-medium">{m.name}</p>
                <p className="text-muted truncate text-sm">
                  {SOURCES[m.source]} {when(m.created_at)} · {clock(m.duration_seconds)} · {bytes(m.size_bytes)}
                </p>
              </div>
              {m.ai_generated && <Badge>AI-generated</Badge>}
              <div className="flex">
                <DownloadMenu id={m.id} name={m.name} video={m.source === "video"} />
                <IconButton label={`Edit ${m.name}`} onClick={() => setEditing(m)}>
                  <Pencil className="size-5" />
                </IconButton>
                <Confirm
                  title={`Delete “${m.name}”?`}
                  body="The file can't be brought back. Transcripts made from it are kept."
                  action="Delete file"
                  onConfirm={async () => {
                    await api(`/media/${m.id}`, "DELETE");
                    await refresh("/media", "/projects");
                  }}
                  trigger={(open) => (
                    <IconButton label={`Delete ${m.name}`} onClick={open}>
                      <Trash2 className="size-5" />
                    </IconButton>
                  )}
                />
              </div>
            </li>
          );
        })}
      </ul>
      <Dialog title="Edit file" open={editing !== null} onClose={() => setEditing(null)}>
        {editing && <EditForm media={editing} onDone={() => setEditing(null)} />}
      </Dialog>
    </>
  );
}

function EditForm({ media, onDone }: { media: Media; onDone: () => void }) {
  const { data: projects } = useApi<Project[]>("/projects");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        setBusy(true);
        const ok = await attempt(async () => {
          await api(`/media/${media.id}`, "PATCH", { name: form.get("name"), project_id: form.get("project") || null });
          await refresh("/media", "/projects");
        });
        setBusy(false);
        if (ok) onDone();
      }}
    >
      <Field label="Name">{(id) => <input id={id} name="name" className="input" required maxLength={255} defaultValue={media.name} />}</Field>
      {projects && (
        <Field label="Project">
          {(id) => (
            <Select id={id} name="project" defaultValue={media.project_id ?? ""}>
              <option value="">None</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <div className="flex justify-end gap-2 pt-2">
        <Button onClick={onDone}>Cancel</Button>
        <Button type="submit" kind="primary" busy={busy}>
          Save
        </Button>
      </div>
    </form>
  );
}
