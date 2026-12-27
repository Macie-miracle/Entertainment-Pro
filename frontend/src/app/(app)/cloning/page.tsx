"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { JobProgress, useJob } from "@/components/jobs";
import { MediaPicker } from "@/components/media-picker";
import { attempt, Badge, Button, buttonClass, Confirm, Empty, Field, Loading, Notice, PageTitle, Select, toast } from "@/components/ui";
import { ApiError, api, type CustomVoice, type Job, type Media, type ModelCenter, refresh, useApi } from "@/lib/api";
import { forPrice, PROVIDERS, when } from "@/lib/format";

export default function CloningPage() {
  const { data: voices, error } = useApi<CustomVoice[]>("/custom-voices");
  const [draft, setDraft] = useState<CustomVoice | null>(null);
  return (
    <>
      <PageTitle title="Voice cloning">Make a copy of your own voice, or of someone who agrees. Nothing is made until the speaker has read a consent statement aloud.</PageTitle>
      {draft ? <Record voice={draft} onClose={() => setDraft(null)} /> : <Start onStart={setDraft} />}
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Your voices</h2>
        {!voices ? <Loading error={error} /> : <VoiceList voices={voices.filter((v) => v.status !== "draft")} />}
      </section>
    </>
  );
}

function Start({ onStart }: { onStart: (v: CustomVoice) => void }) {
  const { data: models } = useApi<ModelCenter>("/models");
  const [busy, setBusy] = useState(false);
  const [provider, setProvider] = useState("local");
  const connected = models?.providers.find((p) => p.id === "elevenlabs")?.connected;
  return (
    <form
      className="panel max-w-2xl space-y-5 p-5"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        setBusy(true);
        await attempt(async () => onStart(await api<CustomVoice>("/custom-voices/clones", "POST", Object.fromEntries(f))));
        setBusy(false);
      }}
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Speaker's full name" hint="They will say it in the statement.">
          {(id) => <input id={id} name="speaker_name" className="input" required maxLength={80} />}
        </Field>
        <Field label="Name for the voice">{(id) => <input id={id} name="name" className="input" required maxLength={80} />}</Field>
        <Field label="Gender">
          {(id) => (
            <Select id={id} name="gender" defaultValue="unspecified">
              <option value="unspecified">Not stated</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
            </Select>
          )}
        </Field>
        <Field label="Language of the statement">
          {(id) => (
            <Select id={id} name="statement_language">
              <option value="en">English</option>
              <option value="km">Khmer</option>
            </Select>
          )}
        </Field>
        <Field
          label="Made with"
          hint={provider === "local" ? "Free and private. Speaks English only, and how close it sounds varies." : "Speaks every language here, Khmer included. The recordings are sent to ElevenLabs."}
        >
          {(id) => (
            <Select id={id} name="provider" value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="local">{PROVIDERS.local}</option>
              <option value="elevenlabs" disabled={!connected}>
                {PROVIDERS.elevenlabs}
                {connected ? "" : " (not connected)"}
              </option>
            </Select>
          )}
        </Field>
      </div>
      <Button type="submit" kind="primary" busy={busy}>
        Get the consent statement
      </Button>
    </form>
  );
}

function Record({ voice, onClose }: { voice: CustomVoice; onClose: () => void }) {
  const [sample, setSample] = useState<Media | null>(null);
  const [consent, setConsent] = useState<Media | null>(null);
  const [cost, setCost] = useState<number | null>(null);
  const [problem, setProblem] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const job = useJob(jobId);
  const working = jobId !== null && (!job || job.status === "queued" || job.status === "running");
  const path = `/custom-voices/clones/${voice.id}`;
  /** A result about the old file must not stay next to the new one. */
  const choose = (set: (m: Media | null) => void) => (m: Media | null) => {
    set(m);
    if (!working) setJobId(null);
  };
  const sampleId = sample?.id;
  const consentId = consent?.id;

  useEffect(() => {
    setCost(null);
    setProblem("");
    if (!sampleId || !consentId) return;
    let stale = false;
    api<{ cost_usd: number }>(`${path}/estimate`, "POST", { sample_ids: [sampleId], consent_id: consentId }).then(
      (e) => !stale && setCost(e.cost_usd),
      (e) => !stale && setProblem(e instanceof ApiError ? e.message : "The recordings can't be checked right now."),
    );
    return () => {
      stale = true;
    };
  }, [path, sampleId, consentId]);

  useEffect(() => {
    if (job?.status !== "succeeded") return;
    toast("The voice is ready.");
    refresh("/custom-voices", "/voices", "/usage");
    onClose();
  }, [job?.status, onClose]);

  return (
    <section className="max-w-2xl space-y-6" aria-label={`Recordings for ${voice.name}`}>
      <div>
        <h2 className="font-semibold">1. Speak freely</h2>
        <p className="text-muted mb-3 text-sm">
          Upload a video, sound file or voice recording, or record now. Use about 30 seconds of only {voice.speaker_name}, in a quiet room. At least 10
          seconds of speech is needed.
        </p>
        <MediaPicker value={sample} onChange={choose(setSample)} />
      </div>
      <div>
        <h2 className="font-semibold">2. Read the consent statement</h2>
        <p className="text-muted mb-3 text-sm">
          {voice.speaker_name} reads this aloud. Record it here, or upload a video or voice recording of it. The code is new each time, so an older recording
          won&apos;t work.
        </p>
        <blockquote lang={voice.statement_language ?? "en"} className="panel mb-3 px-5 py-4 text-lg leading-relaxed">
          {voice.statement}
        </blockquote>
        <MediaPicker value={consent} onChange={choose(setConsent)} library={false} />
      </div>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {jobId && <JobProgress job={job} />}
      <div className="flex flex-wrap gap-2">
        <Button
          kind="primary"
          busy={busy || working}
          disabled={cost === null}
          onClick={async () => {
            setBusy(true);
            await attempt(async () => {
              const body = { sample_ids: [sampleId], consent_id: consentId, approved_cost_usd: cost };
              setJobId((await api<Job>(`${path}/verify`, "POST", body)).id);
            });
            setBusy(false);
          }}
        >
          {cost ? `Check consent and make the voice ${forPrice(cost)}` : "Check consent and make the voice"}
        </Button>
        {!working && (
          <Button
            onClick={() =>
              attempt(async () => {
                await api(`/custom-voices/${voice.id}`, "DELETE");
                onClose();
              })
            }
          >
            Cancel
          </Button>
        )}
      </div>
    </section>
  );
}

function likeness(similarity: number): string {
  if (similarity >= 0.6) return "Sounds very close to the speaker";
  if (similarity >= 0.4) return "Sounds similar to the speaker";
  return "Only slightly like the speaker. A longer, cleaner sample may help";
}

function VoiceList({ voices }: { voices: CustomVoice[] }) {
  if (voices.length === 0) return <Empty title="No voices yet">Voices you clone or design are listed here.</Empty>;
  const change = async (path: string, method: string) => {
    try {
      await api(path, method);
    } finally {
      await refresh("/custom-voices", "/voices");
    }
  };
  return (
    <ul className="panel divide-line divide-y">
      {voices.map((v) => (
        <li key={v.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
          <div className="min-w-0 flex-1 basis-64">
            <p className="font-medium">
              {v.name} <Badge>{v.kind === "clone" ? "Cloned" : "Designed"}</Badge> {v.status === "withdrawn" && <Badge tone="bad">Switched off</Badge>}
            </p>
            <p className="text-muted text-sm">
              {v.kind === "clone" && v.consented_at ? `${v.speaker_name} agreed ${when(v.consented_at)}` : v.description || `Made ${when(v.created_at)}`}
              {" · "}
              {PROVIDERS[v.provider]}
            </p>
            {v.status === "ready" && v.checks?.similarity != null && <p className="text-muted text-sm">{likeness(v.checks.similarity)}.</p>}
            {v.provider_copy && <p className="text-warn text-sm">ElevenLabs could not delete its copy yet. Press Delete to try again.</p>}
          </div>
          {v.status === "ready" && v.voice_key && (
            <Link href={`/speech?voice=${encodeURIComponent(v.voice_key)}&language=${v.provider === "local" ? "en" : "km"}`} className={buttonClass("plain", "sm")}>
              Use
            </Link>
          )}
          {v.status === "ready" && v.speaker_token && (
            <>
              <Button
                size="sm"
                onClick={() => attempt(() => navigator.clipboard.writeText(`${location.origin}/consent/${v.speaker_token}`), "Link copied. Send it to the speaker.")}
                title="With this link the speaker can withdraw at any time, without an account."
              >
                Copy speaker&apos;s link
              </Button>
              <Confirm
                title={`Withdraw consent for ${v.name}?`}
                body="The voice stops at once, also in jobs that are running, and its recordings are deleted. This can't be undone. Audio you already made stays in your library."
                action="Withdraw consent"
                onConfirm={() => change(`/custom-voices/${v.id}/withdraw`, "POST")}
                trigger={(open) => (
                  <Button size="sm" onClick={open}>
                    Withdraw consent
                  </Button>
                )}
              />
            </>
          )}
          <Confirm
            title={`Delete ${v.name}?`}
            body="The voice and the record of its consent are deleted. This can't be undone. Audio you already made stays in your library."
            action="Delete voice"
            onConfirm={() => change(`/custom-voices/${v.id}`, "DELETE")}
            trigger={(open) => (
              <Button size="sm" onClick={open} aria-label={`Delete ${v.name}`}>
                Delete
              </Button>
            )}
          />
        </li>
      ))}
    </ul>
  );
}
