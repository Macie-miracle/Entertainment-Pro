"use client";

import { Copy, ExternalLink, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { attempt, Button, buttonClass, Confirm, Dialog, Field, IconButton, Loading, PageTitle } from "@/components/ui";
import { type ApiKey, api, refresh, useApi } from "@/lib/api";
import { when } from "@/lib/format";

const examples = (origin: string) => ({
  cURL: `# Start a job. The answer contains its "id".
curl ${origin}/api/v1/tts \\
  -H "Authorization: Bearer $VOCAL_EXPERT_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"text": "Welcome to the show.", "language": "en"}'

# Ask until "status" is "succeeded", then use "result.media_id".
curl ${origin}/api/v1/jobs/JOB_ID -H "Authorization: Bearer $VOCAL_EXPERT_KEY"

curl "${origin}/api/v1/media/MEDIA_ID/download?format=mp3" \\
  -H "Authorization: Bearer $VOCAL_EXPERT_KEY" -o speech.mp3`,
  Python: `import os, time
import httpx  # pip install httpx

api = httpx.Client(
    base_url="${origin}/api/v1",
    headers={"Authorization": f"Bearer {os.environ['VOCAL_EXPERT_KEY']}"},
)
job = api.post("/tts", json={"text": "Welcome to the show.", "language": "en"}).raise_for_status().json()
while job["status"] in ("queued", "running"):
    time.sleep(1)
    job = api.get(f"/jobs/{job['id']}").raise_for_status().json()
if job["status"] != "succeeded":
    raise SystemExit(job["error"] or job["status"])
audio = api.get(f"/media/{job['result']['media_id']}/download", params={"format": "mp3"}).raise_for_status()
open("speech.mp3", "wb").write(audio.content)`,
  JavaScript: `import { writeFile } from "node:fs/promises";

const headers = { Authorization: \`Bearer \${process.env.VOCAL_EXPERT_KEY}\`, "Content-Type": "application/json" };
async function call(path, options) {
  const r = await fetch("${origin}/api/v1" + path, { headers, ...options });
  if (!r.ok) throw new Error((await r.json()).detail);
  return r;
}

const body = JSON.stringify({ text: "Welcome to the show.", language: "en" });
let job = await (await call("/tts", { method: "POST", body })).json();
while (job.status === "queued" || job.status === "running") {
  await new Promise((done) => setTimeout(done, 1000));
  job = await (await call("/jobs/" + job.id)).json();
}
if (job.status !== "succeeded") throw new Error(job.error ?? job.status);
const audio = await call(\`/media/\${job.result.media_id}/download?format=mp3\`);
await writeFile("speech.mp3", Buffer.from(await audio.arrayBuffer()));`,
});

const copy = (text: string) => attempt(() => navigator.clipboard.writeText(text), "Copied.");

export default function DeveloperPage() {
  const { data, error } = useApi<ApiKey[]>("/api-keys");
  const [name, setName] = useState("");
  const [created, setCreated] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [origin, setOrigin] = useState("");
  const [lang, setLang] = useState<"cURL" | "Python" | "JavaScript">("cURL");
  useEffect(() => setOrigin(location.origin), []);
  const code = examples(origin)[lang];

  return (
    <>
      <PageTitle
        title="Developer API"
        actions={
          <a href="/api/docs" target="_blank" rel="noreferrer" className={buttonClass()}>
            API reference <ExternalLink className="size-4" aria-hidden />
          </a>
        }
      >
        Everything the app does with speech, transcripts, files and projects is available over HTTP. Each key may send 120 requests a minute.
      </PageTitle>
      <section>
        <h2 className="mb-3 text-lg font-semibold">Keys</h2>
        <form
          className="mb-4 flex max-w-lg items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            await attempt(async () => {
              setCreated((await api<{ key: string }>("/api-keys", "POST", { name })).key);
              setName("");
              await refresh("/api-keys");
            });
            setBusy(false);
          }}
        >
          <div className="flex-1">
            <Field label="Name for a new key">
              {(id) => <input id={id} className="input" required maxLength={80} placeholder="Website" value={name} onChange={(e) => setName(e.target.value)} />}
            </Field>
          </div>
          <Button type="submit" kind="primary" busy={busy}>
            Create key
          </Button>
        </form>
        {!data ? (
          <Loading error={error} />
        ) : data.length === 0 ? (
          <p className="text-muted">No keys yet.</p>
        ) : (
          <ul className="panel divide-line divide-y">
            {data.map((k) => (
              <li key={k.id} className="flex items-center gap-3 px-4 py-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{k.name}</p>
                  <p className="text-muted text-sm">
                    <code>{k.prefix}…</code> {k.last_used_at ? `last used ${when(k.last_used_at)}` : "never used"}
                  </p>
                </div>
                <Confirm
                  title={`Delete the key “${k.name}”?`}
                  body="Anything using it stops working right away."
                  action="Delete key"
                  onConfirm={async () => {
                    await api(`/api-keys/${k.id}`, "DELETE");
                    await refresh("/api-keys");
                  }}
                  trigger={(open) => (
                    <IconButton label={`Delete key ${k.name}`} onClick={open}>
                      <Trash2 className="size-5" />
                    </IconButton>
                  )}
                />
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="mt-10">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Generate speech from code</h2>
          <div className="flex gap-1" role="group" aria-label="Language of the example">
            {(["cURL", "Python", "JavaScript"] as const).map((l) => (
              <Button key={l} size="sm" kind="quiet" aria-pressed={l === lang} className={l === lang ? "bg-accent-soft text-accent" : ""} onClick={() => setLang(l)}>
                {l}
              </Button>
            ))}
          </div>
        </div>
        <div className="panel relative">
          <IconButton label="Copy example" className="absolute top-1 right-1" onClick={() => copy(code)}>
            <Copy className="size-4" />
          </IconButton>
          {/* Focusable, so a keyboard can scroll it sideways. */}
          <pre tabIndex={0} role="region" aria-label={`${lang} example`} className="overflow-x-auto p-4 pr-12 text-sm leading-relaxed">
            <code>{code}</code>
          </pre>
        </div>
      </section>
      <Dialog title="Your new key" open={created !== null} onClose={() => setCreated(null)}>
        <p className="text-muted mb-3">Copy it now and keep it somewhere safe. You won’t be able to see it again.</p>
        <div className="flex gap-2">
          <input className="input font-mono text-sm" readOnly aria-label="New key" value={created ?? ""} onFocus={(e) => e.target.select()} />
          <Button kind="primary" onClick={() => copy(created ?? "")}>
            Copy
          </Button>
        </div>
      </Dialog>
    </>
  );
}
