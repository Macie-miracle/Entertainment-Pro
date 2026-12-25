"use client";

import { Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useState } from "react";
import { MediaList } from "@/components/media-list";
import { MediaPicker } from "@/components/media-picker";
import { ProjectForm } from "@/components/project-form";
import { TranscriptList } from "@/components/transcript-list";
import { buttonClass, Confirm, Dialog, IconButton, Loading, PageTitle } from "@/components/ui";
import { api, type MediaPage, type Project, refresh, type TranscriptSummary, useApi } from "@/lib/api";

export default function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { data: project, error } = useApi<Project>(`/projects/${id}`);
  const { data: media } = useApi<MediaPage>(`/media?limit=100&project_id=${id}`);
  const { data: transcripts } = useApi<TranscriptSummary[]>(`/transcripts?project_id=${id}`);
  const [editing, setEditing] = useState(false);
  if (!project) return <Loading error={error} />;
  return (
    <>
      <PageTitle
        title={project.name}
        actions={
          <>
            <Link href={`/speech?project=${id}`} className={buttonClass("primary")}>
              Generate speech
            </Link>
            <IconButton label="Edit project" onClick={() => setEditing(true)}>
              <Pencil className="size-5" />
            </IconButton>
            <Confirm
              title="Delete this project?"
              body="Its files and transcripts stay in your library."
              action="Delete project"
              onConfirm={async () => {
                await api(`/projects/${id}`, "DELETE");
                router.push("/projects");
                await refresh("/projects?", "/media", "/transcripts");
              }}
              trigger={(open) => (
                <IconButton label="Delete project" onClick={open}>
                  <Trash2 className="size-5" />
                </IconButton>
              )}
            />
          </>
        }
      >
        {project.description}
      </PageTitle>
      <MediaPicker value={null} onChange={() => {}} projectId={id} library={false} />
      <section className="mt-8">
        <h2 className="mb-3 text-lg font-semibold">Files</h2>
        {!media ? <Loading /> : media.items.length ? <MediaList items={media.items} /> : <p className="text-muted">Upload a file, or generate speech for this project.</p>}
      </section>
      <section className="mt-8">
        <h2 className="mb-3 text-lg font-semibold">Transcripts</h2>
        {transcripts ? <TranscriptList items={transcripts} /> : <Loading />}
      </section>
      <Dialog title="Edit project" open={editing} onClose={() => setEditing(false)}>
        <ProjectForm
          action="Save"
          initial={project}
          onSave={async (body) => {
            await api(`/projects/${id}`, "PUT", body);
            await refresh("/projects");
            setEditing(false);
          }}
        />
      </Dialog>
    </>
  );
}
