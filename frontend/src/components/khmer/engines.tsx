"use client";

import { Download, RotateCcw } from "lucide-react";
import { useEffect } from "react";
import { useApi } from "@/lib/api";
import { bytes } from "@/lib/format";
import { type Choice, type CloudProvider, forget, prepare, useReadiness } from "@/lib/khmer/engine";
import { type Feature, MODELS, modelSize } from "@/lib/khmer/models";
import { attempt, Badge, Button, Field, Notice, Select } from "../ui";

export type Engines = { cloud: boolean; tts: Choice; stt: Choice };
export const NO_CLOUD: Engines = { cloud: false, tts: null, stt: null };
const NAMES: Record<Feature, string> = { tts: "Text to speech", stt: "Speech to text" };
/** The cloud service to use, if any. One with conditions doesn't count until the person has agreed to them. */
export function chosen(e: Engines, f: Feature): Choice {
  const c = e.cloud ? e[f] : null;
  return c && (c.noncommercial || !c.attribution) ? c : null;
}

export function Readiness({ engines }: { engines: Engines }) {
  const device = useReadiness();
  return (
    <section aria-label="Readiness" className="panel divide-line divide-y">
      {(["tts", "stt"] as const).map((f) => {
        const r = device[f];
        const cloud = chosen(engines, f);
        return (
          <div key={f} className="space-y-2 p-4" data-testid={`ready-${f}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold">{NAMES[f]}</h2>
              <span className="flex flex-wrap gap-1.5" role="status">
                {cloud && <Badge tone="good">Ready in cloud</Badge>}
                {r.state === "ready" && <Badge tone="good">Ready offline</Badge>}
                {r.state === "downloading" && <Badge tone="accent">Downloading {Math.floor(r.progress * 100)}%</Badge>}
                {r.state === "loading" && <Badge tone="accent">Starting</Badge>}
                {r.state === "missing" && <Badge>Not downloaded</Badge>}
                {r.state === "failed" && <Badge tone="bad">Didn’t finish</Badge>}
                {r.state === "unsupported" && <Badge tone="bad">Not possible here</Badge>}
              </span>
            </div>
            <p className="text-muted text-sm">Active engine: {cloud ? cloud.name : `on this device, ${MODELS[f].title}`}</p>
            {r.state === "downloading" && <progress className="w-full" value={r.progress} aria-label={`${NAMES[f]} download`} />}
            {(r.state === "failed" || r.state === "unsupported") && <Notice tone="bad">{r.message}</Notice>}
            {(r.state === "missing" || r.state === "failed") && (
              <Button size="sm" onClick={() => attempt(() => prepare(f))}>
                {r.state === "failed" ? <RotateCcw className="size-4" aria-hidden /> : <Download className="size-4" aria-hidden />}
                {r.state === "failed" ? "Try again" : `Download, ${bytes(modelSize(f))}`}
              </Button>
            )}
            {r.state === "ready" && (
              <button type="button" className="text-muted text-sm underline" onClick={() => attempt(() => forget(f), "Removed from this device.")}>
                Remove from this device
              </button>
            )}
          </div>
        );
      })}
      <p className="text-muted p-4 text-sm">Sound editing and effects are always ready offline. Each model downloads once, the first time you use it.</p>
    </section>
  );
}

const pick = (p: CloudProvider, voice: string, noncommercial: boolean): Choice => ({ provider: p.id, name: p.name, voice, noncommercial, attribution: p.attribution });

export function EnginePicker({ value, onChange }: { value: Engines; onChange: (e: Engines) => void }) {
  const { data } = useApi<CloudProvider[]>(value.cloud ? "/khmer/cloud" : null, { revalidateOnFocus: false });
  const usable = (f: Feature, id: string | undefined) => data?.find((p) => p.id === id && p.ready && p[f]);

  const choose = (f: Feature, id: string, voice?: string, noncommercial = false) => {
    const p = usable(f, id);
    return p ? pick(p, voice ?? p.voices[0]?.id ?? "", noncommercial) : null;
  };
  // Takes the first service that is ready and asks nothing of the person.
  useEffect(() => {
    if (!value.cloud || !data) return;
    const first = (f: Feature) => data.find((p) => p.ready && p[f] && !p.noncommercial);
    const tts = usable("tts", value.tts?.provider) ? value.tts : choose("tts", first("tts")?.id ?? "");
    const stt = usable("stt", value.stt?.provider) ? value.stt : choose("stt", first("stt")?.id ?? "");
    if (tts !== value.tts || stt !== value.stt) onChange({ cloud: true, tts, stt });
  }, [data, value.cloud]);

  const receivers = data?.filter((p) => p.id === value.tts?.provider || p.id === value.stt?.provider) ?? [];
  const voices = data?.find((p) => p.id === value.tts?.provider)?.voices ?? [];
  return (
    <section aria-label="Where it runs" className="space-y-4">
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Where it runs</legend>
        <div className="space-y-2">
          {[
            { cloud: false, label: "On this device", text: "Private, and works offline." },
            { cloud: true, label: "Free cloud", text: "Sends your text or recording to a provider. Falls back to this device." },
          ].map((o) => (
            <label key={o.label} className={`panel flex cursor-pointer gap-3 p-3 ${value.cloud === o.cloud ? "border-accent" : ""}`}>
              <input type="radio" name="khmer-engine" className="mt-1" checked={value.cloud === o.cloud} onChange={() => onChange(o.cloud ? { ...NO_CLOUD, cloud: true } : NO_CLOUD)} />
              <span>
                <span className="font-medium">{o.label}</span>
                <span className="text-muted block text-sm">{o.text}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {value.cloud && (
        <>
          {data && !data.some((p) => p.ready) && (
            <Notice>No free cloud service is available right now, so everything runs on this device.</Notice>
          )}
          {data?.some((p) => p.ready) &&
            (["tts", "stt"] as const).map((f) => (
              <Field key={f} label={`${NAMES[f]} with`}>
                {(id) => (
                  <Select id={id} value={value[f]?.provider ?? ""} onChange={(e) => onChange({ ...value, [f]: choose(f, e.target.value) })}>
                    <option value="">This device</option>
                    {data.filter((p) => p[f]).map((p) => (
                      <option key={p.id} value={p.id} disabled={!p.ready}>
                        {p.name}
                        {!p.ready && " (not available)"}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ))}
          {value.tts && voices.length > 0 && (
            <Field label="Cloud voice">
              {(id) => (
                <Select id={id} value={value.tts?.voice} onChange={(e) => value.tts && onChange({ ...value, tts: { ...value.tts, voice: e.target.value } })}>
                  {voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}
                      {v.gender && `, ${v.gender}`}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          {receivers.map((p) => {
            const what = [value.tts?.provider === p.id && "your text", value.stt?.provider === p.id && "your recording"].filter(Boolean).join(" and ");
            const agreed = [value.tts, value.stt].filter((c) => c?.provider === p.id).every((c) => c?.noncommercial);
            return (
              <div key={p.id} className="bg-sunk space-y-2 rounded-lg p-3 text-sm">
                <p>
                  <strong>
                    {p.company} will receive {what}.
                  </strong>{" "}
                  {p.terms}
                </p>
                {p.noncommercial && (
                  <label className="flex gap-2">
                    <input
                      type="checkbox"
                      checked={agreed}
                      onChange={(e) => {
                        const set = (c: Choice): Choice => (c?.provider === p.id ? { ...c, noncommercial: e.target.checked } : c);
                        onChange({ ...value, tts: set(value.tts), stt: set(value.stt) });
                      }}
                    />
                    My use is noncommercial
                  </label>
                )}
              </div>
            );
          })}
          {data && (
            <ul className="text-muted space-y-1.5 text-sm">
              {data.filter((p) => !p.ready).map((p) => (
                <li key={p.id}>
                  {p.name}: {p.reason}
                </li>
              ))}
              <li>
                Kiri TTS: Paid API plan required, so it isn’t used here.{" "}
                <a href="https://www.kiritts.com/text-to-speech" target="_blank" rel="noreferrer" className="text-accent underline">
                  Try its free personal demo
                </a>
              </li>
            </ul>
          )}
        </>
      )}
    </section>
  );
}

