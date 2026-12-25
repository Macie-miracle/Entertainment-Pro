"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ProjectForm } from "@/components/project-form";
import { Button, Dialog, Empty, Loading, PageTitle } from "@/components/ui";
import { api, type Project, refresh, useApi } from "@/lib/api";
import { plural } from "@/lib/format";

export default function ProjectsPage() {
  const router = useRouter();
  const { data, error } = useApi<Project[]>("/projects");
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageTitle
        title="Projects"
        actions={
          <Button kind="primary" onClick={() => setCreating(true)}>
            New project
          </Button>
        }
      >
        Keep the audio and transcripts for one piece of work together.
      </PageTitle>
      {!data ? (
        <Loading error={error} />
      ) : data.length === 0 ? (
        <Empty title="No projects yet">Create one for an ad, an episode or a client.</Empty>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.map((p) => (
            <li key={p.id}>
              <Link href={`/projects/${p.id}`} className="panel hover:border-accent block h-full p-5 transition-colors">
                <h2 className="truncate font-semibold">{p.name}</h2>
                {p.description && <p className="text-muted mt-1 line-clamp-2 text-sm">{p.description}</p>}
                <p className="text-muted mt-3 text-sm">
                  {plural(p.media_count, "file")}, {plural(p.transcript_count, "transcript")}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Dialog title="New project" open={creating} onClose={() => setCreating(false)}>
        <ProjectForm
          action="Create project"
          onSave={async (body) => {
            const p = await api<Project>("/projects", "POST", body);
            await refresh("/projects");
            router.push(`/projects/${p.id}`);
          }}
        />
      </Dialog>
    </>
  );
}
