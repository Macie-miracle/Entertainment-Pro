"use client";

import { useState } from "react";
import { DownloadMenu, JobList } from "@/components/jobs";
import { MediaPicker } from "@/components/media-picker";
import { PlayButton } from "@/components/player";
import { attempt, Button, Field, PageTitle, Select } from "@/components/ui";
import { api, type Job, type Measurements, type Media, type ModelCenter, refresh, useApi } from "@/lib/api";
import { clock, FORMATS } from "@/lib/format";

const SWITCHES = [
  ["trim_silence", "Shorten long silences", "Cuts gaps to under half a second or so."],
  ["compress", "Even out loud and quiet parts", "Good for speech recorded at a changing distance."],
  ["clarity", "Make the voice clearer", "Less mud, more presence."],
  ["de_ess", "Soften sharp S sounds", ""],
  ["wind", "Cut wind and rumble", "Removes sound below 100 Hz."],
  ["repair_clipping", "Repair distorted peaks", "For recordings that were too loud."],
] as const;
type Switch = (typeof SWITCHES)[number][0];

export default function EnhancePage() {
  const { data: models } = useApi<ModelCenter>("/models");
  const [media, setMedia] = useState<Media | null>(null);
  const [noise, setNoise] = useState("gentle");
  const [hum, setHum] = useState("off");
  const [loudness, setLoudness] = useState("-16");
  const [format, setFormat] = useState("wav");
  const [on, setOn] = useState<Partial<Record<Switch, boolean>>>({});
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const { data: job } = useApi<Job>(jobId && `/jobs/${jobId}`, {
    refreshInterval: (j) => (!j || j.status === "queued" || j.status === "running" ? 1000 : 0),
  });
  const isolation = models?.packs.find((p) => p.purpose === "Voice isolation")?.installed;
  const nothing = noise === "off" && hum === "off" && loudness === "off" && !Object.values(on).some(Boolean);

  async function start() {
    if (!media) return;
    setBusy(true);
    await attempt(async () => {
      const options = { noise_reduction: noise, hum, loudness, ...on };
      const j = await api<Job>("/enhance", "POST", { media_id: media.id, options, format });
      setJobId(j.id);
      await refresh("/jobs?");
    });
    setBusy(false);
  }

  return (
    <>
      <PageTitle title="Audio clean-up">Your original stays untouched. The cleaned version is saved as a new file.</PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0 space-y-4">
          <MediaPicker
            value={media}
            onChange={(m) => {
              setMedia(m);
              setJobId(null);
            }}
          />
          <fieldset className="panel p-4">
            <legend className="sr-only">Improvements</legend>
            <div className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
              {SWITCHES.map(([key, label, hint]) => (
                <label key={key} className="flex gap-3 py-2">
                  <input type="checkbox" className="mt-1 size-4 shrink-0" checked={on[key] ?? false} onChange={(e) => setOn({ ...on, [key]: e.target.checked })} />
                  <span>
                    <span className="block font-medium">{label}</span>
                    {hint && <span className="text-muted block text-sm">{hint}</span>}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <Button kind="primary" busy={busy} disabled={!media || nothing} onClick={start}>
            Clean up audio
          </Button>
          {job?.status === "succeeded" && job.result?.before && job.result.after && media && job.result.media_id && (
            <Comparison original={media} result={job.result.media_id} before={job.result.before} after={job.result.after} />
          )}
        </div>
        <section aria-label="Clean-up settings" className="space-y-5">
          <Field
            label="Background noise"
            hint={{ off: "", gentle: "Keeps full sound quality. Safe for music.", voice: "Keeps only speech and removes music. The result is mono with less treble." }[noise]}
          >
            {(id) => (
              <Select id={id} value={noise} onChange={(e) => setNoise(e.target.value)}>
                <option value="off">Leave as is</option>
                <option value="gentle">Reduce gently</option>
                {isolation && <option value="voice">Isolate the voice</option>}
              </Select>
            )}
          </Field>
          <Field label="Electrical hum" hint={hum === "off" ? undefined : "Cambodia and Europe use 50 Hz, the US 60 Hz."}>
            {(id) => (
              <Select id={id} value={hum} onChange={(e) => setHum(e.target.value)}>
                <option value="off">Leave as is</option>
                <option value="50">Remove 50 Hz</option>
                <option value="60">Remove 60 Hz</option>
              </Select>
            )}
          </Field>
          <Field label="Loudness">
            {(id) => (
              <Select id={id} value={loudness} onChange={(e) => setLoudness(e.target.value)}>
                <option value="-14">Streaming and social (−14 LUFS)</option>
                <option value="-16">Podcast (−16 LUFS)</option>
                <option value="-23">Broadcast TV (−23 LUFS)</option>
                <option value="off">Leave as is</option>
              </Select>
            )}
          </Field>
          <Field label="File format">
            {(id) => (
              <Select id={id} value={format} onChange={(e) => setFormat(e.target.value)}>
                {FORMATS.map((f) => (
                  <option key={f} value={f}>
                    {f.toUpperCase()}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </section>
      </div>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Recent clean-ups</h2>
        <JobList type="enhance" empty="Files you clean up will show up here." />
      </section>
    </>
  );
}

function Comparison({ original, result, before, after }: { original: Media; result: string; before: Measurements; after: Measurements }) {
  const unit = (v: number | null, u: string) => (v === null ? "Silent" : `${v.toFixed(1)} ${u}`);
  const rows: [string, (m: Measurements) => string][] = [
    ["Loudness", (m) => unit(m.loudness_lufs, "LUFS")],
    ["Highest peak", (m) => unit(m.true_peak_db, "dB")],
    ["Voice above background", (m) => (m.signal_to_noise_db === null ? "Too short to tell" : `${m.signal_to_noise_db.toFixed(1)} dB`)],
    ["Length", (m) => clock(m.duration_seconds)],
  ];
  const name = `${original.name} (cleaned up)`;
  return (
    <section className="panel overflow-x-auto p-4" aria-label="Before and after">
      <table className="w-full min-w-80 text-sm">
        <thead>
          <tr className="text-left">
            <th scope="col">
              <span className="sr-only">Measurement</span>
            </th>
            <th scope="col" className="font-semibold">
              <span className="flex items-center">
                Before <PlayButton track={{ id: original.id, name: original.name, duration: original.duration_seconds }} />
              </span>
            </th>
            <th scope="col" className="font-semibold">
              <span className="flex items-center">
                After <PlayButton track={{ id: result, name, duration: after.duration_seconds }} />
                <DownloadMenu id={result} name={name} />
              </span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label} className="border-line border-t">
              <th scope="row" className="text-muted py-2 pr-3 text-left font-normal">
                {label}
              </th>
              <td>{value(before)}</td>
              <td className="font-medium">{value(after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {before.findings.length > 0 && (
        <div className="border-line mt-1 border-t pt-3 text-sm">
          <p className="font-medium">Found in the original</p>
          <ul className="text-muted mt-1 list-disc pl-5">
            {before.findings.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
