"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { JobProgress, useJob } from "@/components/jobs";
import { MediaPicker } from "@/components/media-picker";
import { PlayButton } from "@/components/player";
import { attempt, Badge, Button, buttonClass, Confirm, Empty, Field, Loading, Notice, PageTitle, Select, toast } from "@/components/ui";
import { ApiError, api, type CustomVoice, type Job, type Media, type ModelCenter, refresh, useApi } from "@/lib/api";
import { bytes, clock, forPrice, PROVIDERS, when } from "@/lib/format";

export default function CloningPage() {
  const { data: voices, error } = useApi<CustomVoice[]>("/custom-voices");
  const { data: models } = useApi<ModelCenter>("/models");
  const [draft, setDraft] = useState<CustomVoice | null>(null);
  const connected = models?.providers.some((p) => p.id === "elevenlabs" && p.connected) ?? false;
  const khmer = models ? models.packs.some((p) => p.id === "whisper-base-khmer" && p.installed) || models.providers.some((p) => p.is_cloud && p.connected) : false;
  return (
    <>
      <PageTitle title="Voice cloning">Make a copy of your own voice, or of someone who agrees. Nothing is made until the speaker has read a consent statement aloud.</PageTitle>
      {draft ? <Record voice={draft} khmer={khmer} onChange={setDraft} onClose={() => setDraft(null)} /> : <Start khmer={khmer} connected={connected} onStart={setDraft} />}
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Your voices</h2>
        {!voices ? <Loading error={error} /> : <VoiceList voices={voices.filter((v) => v.status !== "draft")} />}
      </section>
    </>
  );
}

function Start({ khmer, connected, onStart }: { khmer: boolean; connected: boolean; onStart: (v: CustomVoice) => void }) {
  const [busy, setBusy] = useState(false);
  const [provider, setProvider] = useState("local");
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
        <Field label="Language of the statement" hint="Choose the one the speaker reads best.">
          {(id) => (
            <Select id={id} name="statement_language">
              <option value="en">English</option>
              <option value="km" disabled={!khmer}>
                Khmer{khmer ? "" : " (not installed)"}
              </option>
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

/** The page can't compare the contents, but a copy of a file has the same name, size and length. */
const same = (a: Media, b: Media) => a.id === b.id || (a.name === b.name && a.size_bytes === b.size_bytes && a.duration_seconds === b.duration_seconds);
const MAX_EXTRA = 10;

function Record({ voice, khmer, onChange, onClose }: { voice: CustomVoice; khmer: boolean; onChange: (v: CustomVoice) => void; onClose: () => void }) {
  const [consent, setConsent] = useState<Media | null>(null);
  const [extra, setExtra] = useState<Media[]>([]);
  const [cost, setCost] = useState<number | null>(null);
  const [problem, setProblem] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const job = useJob(jobId);
  const working = jobId !== null && (!job || job.status === "queued" || job.status === "running");
  const path = `/custom-voices/clones/${voice.id}`;
  /** A result about the old files must not stay next to the new ones. */
  const changed = () => {
    if (!working) setJobId(null);
  };
  const consentId = consent?.id;
  const extraIds = extra.map((m) => m.id).join(",");
  const other = voice.statement_language === "km" ? "en" : "km";

  useEffect(() => {
    setCost(null);
    setProblem("");
    if (!consentId) return;
    let stale = false;
    api<{ cost_usd: number }>(`${path}/estimate`, "POST", { sample_ids: extraIds ? extraIds.split(",") : [], consent_id: consentId }).then(
      (e) => !stale && setCost(e.cost_usd),
      (e) => !stale && setProblem(e instanceof ApiError ? e.message : "The recordings can't be checked right now."),
    );
    return () => {
      stale = true;
    };
  }, [path, extraIds, consentId]);

  useEffect(() => {
    if (job?.status !== "succeeded") return;
    toast("The voice is ready.");
    refresh("/custom-voices", "/voices", "/usage");
    onClose();
  }, [job?.status, onClose]);

  return (
    <section className="max-w-2xl space-y-6" aria-label={`Recordings for ${voice.name}`}>
      <div>
        <h2 className="font-semibold">1. Read the consent statement</h2>
        <p className="text-muted mb-3 text-sm">
          {voice.speaker_name} reads this aloud, and can then keep talking about anything. With 30 seconds or more, this one recording is enough. Record it here,
          or upload a video or voice recording of it. The last three words are new each time, so an older video won&apos;t work.
        </p>
        <blockquote lang={voice.statement_language ?? "en"} className="panel mb-3 px-5 py-4 text-lg leading-relaxed">
          {voice.statement}
        </blockquote>
        {!working && (other === "en" || khmer) && (
          <Button
            size="sm"
            className="mb-3"
            onClick={() =>
              attempt(async () => {
                onChange(await api<CustomVoice>(`${path}/statement`, "POST", { statement_language: other }));
                setConsent(null);
                setJobId(null);
              })
            }
          >
            {other === "km" ? "Read it in Khmer instead" : "Read it in English instead"}
          </Button>
        )}
        <MediaPicker
          value={consent}
          onChange={(m) => {
            setConsent(m);
            changed();
          }}
          library={false}
        />
      </div>
      <div>
        <h2 className="font-semibold">2. Add more recordings (optional)</h2>
        <p className="text-muted mb-3 text-sm">
          More speech makes a closer copy. Use videos, voice messages or calls with {voice.speaker_name} in them. Other people are left out by themselves, and
          background noise is reduced when it hides the voice.
        </p>
        <div className="space-y-3">
          {extra.map((m) => (
            <div key={m.id} className="space-y-2">
              <div className="panel flex items-center gap-3 p-3">
                <PlayButton track={{ id: m.id, name: m.name, duration: m.duration_seconds }} />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{m.name}</p>
                  <p className="text-muted text-sm">
                    {clock(m.duration_seconds)}, {bytes(m.size_bytes)}
                  </p>
                </div>
                <Button
                  size="sm"
                  aria-label={`Remove ${m.name}`}
                  onClick={() => {
                    setExtra((all) => all.filter((x) => x.id !== m.id));
                    changed();
                  }}
                >
                  Remove
                </Button>
              </div>
              {consent && same(consent, m) && <Notice>This is the same file as in step 1, so it adds nothing. You can remove it.</Notice>}
            </div>
          ))}
          {extra.length < MAX_EXTRA && (
            <MediaPicker
              value={null}
              multiple
              onChange={(m) => {
                if (m) setExtra((all) => (all.length >= MAX_EXTRA || all.some((x) => same(x, m)) ? all : [...all, m]));
                changed();
              }}
            />
          )}
        </div>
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
              const body = { sample_ids: extra.map((m) => m.id), consent_id: consentId, approved_cost_usd: cost };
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
            {v.status === "ready" && (v.checks?.left_out_seconds ?? 0) >= 3 && (
              <p className="text-muted text-sm">{Math.round(v.checks?.left_out_seconds ?? 0)} seconds in the recordings were not clearly {v.speaker_name} and were left out.</p>
            )}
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
