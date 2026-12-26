/** Speech in Khmer: on this device, or with a free cloud service that hands over to this device when it can't. */
import { useSyncExternalStore } from "react";
import { ApiError } from "@/lib/api";
import { decode, findSpeech, fromSamples, mono16k, RATE, wav } from "./audio";
import { canStore, type Feature, isDownloaded, removeModel } from "./models";
import type { Line } from "./subtitles";
import { sentences, spellOut } from "./text";
import type { Reply, Request } from "./worker";

export type Readiness =
  | { state: "checking" | "missing" | "loading" | "ready" }
  | { state: "downloading"; progress: number }
  | { state: "failed" | "unsupported"; message: string };

let readiness: Record<Feature, Readiness> = { tts: { state: "checking" }, stt: { state: "checking" } };
const watchers = new Set<() => void>();
function set(f: Feature, r: Readiness) {
  readiness = { ...readiness, [f]: r };
  for (const w of watchers) w();
}
const watch = (w: () => void) => {
  watchers.add(w);
  return () => watchers.delete(w);
};
const START = readiness;
export const useReadiness = () => useSyncExternalStore(watch, () => readiness, () => START);

// -- the worker with the models -------------------------------------------------------------------------------

type Waiting = { resolve: (v: unknown) => void; reject: (e: Error) => void; onProgress?: (value: number, step: string) => void };
type Ask = Request extends infer R ? (R extends Request ? Omit<R, "id"> : never) : never;
let worker: Promise<Worker> | null = null;
let next = 1;
const waiting = new Map<number, Waiting>();

/** Keeps the app's own code on this device, so the page also opens without a connection. */
async function keepApp(): Promise<void> {
  if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
  await navigator.serviceWorker.register("/sw.js");
  const { active } = await navigator.serviceWorker.ready;
  if (!navigator.serviceWorker.controller)
    await Promise.race([new Promise((r) => navigator.serviceWorker.addEventListener("controllerchange", r, { once: true })), new Promise((r) => setTimeout(r, 3000))]);
  const paths = performance.getEntriesByType("resource").map((e) => new URL(e.name)).filter((u) => u.origin === location.origin).map((u) => u.pathname + u.search);
  await new Promise<void>((done) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = () => done();
    setTimeout(done, 20_000);
    active?.postMessage({ type: "keep", paths }, [port2]);
  });
}

function startWorker(): Promise<Worker> {
  worker ??= (async () => {
    // First, so that the worker's own files are kept as well.
    await keepApp().catch(() => {});
    const w = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
    w.onmessage = ({ data }: MessageEvent<Reply>) => {
      const job = waiting.get(data.id);
      if (data.type === "progress") return job?.onProgress?.(data.value, data.step);
      waiting.delete(data.id);
      if (data.type === "done") job?.resolve(data.result);
      else job?.reject(new Error(data.message));
    };
    w.onerror = () => {
      // Usually too little memory. The next try starts afresh.
      worker = null;
      w.terminate();
      for (const job of waiting.values()) job.reject(new Error("The Khmer model stopped, probably because this device ran out of memory. Try again."));
      waiting.clear();
    };
    return w;
  })();
  return worker;
}

async function ask<T>(request: Ask, onProgress?: Waiting["onProgress"], transfer: Transferable[] = []): Promise<T> {
  const w = await startWorker();
  return new Promise<T>((resolve, reject) => {
    const id = next++;
    waiting.set(id, { resolve: resolve as (v: unknown) => void, reject, onProgress });
    w.postMessage({ ...request, id }, transfer);
  });
}

export async function checkDownloads() {
  for (const f of ["tts", "stt"] as const) {
    if (readiness[f].state !== "checking") continue;
    if (!canStore()) set(f, { state: "unsupported", message: "This browser can only keep the model when the app is opened at localhost or over https." });
    else {
      const there = await isDownloaded(f);
      if (readiness[f].state === "checking") set(f, { state: there ? "ready" : "missing" });
    }
  }
}

const preparing: Partial<Record<Feature, Promise<void>>> = {};
/** Downloads and starts a model. "Ready offline" is only claimed once it has really started. */
export function prepare(f: Feature): Promise<void> {
  preparing[f] ??= (async () => {
    await checkDownloads();
    const now = readiness[f];
    if (now.state === "ready") return;
    if (now.state === "unsupported") throw new Error(now.message);
    set(f, { state: "downloading", progress: 0 });
    // Asks the browser not to throw the model away when space runs low.
    navigator.storage?.persist?.().catch(() => {});
    try {
      await ask({ type: "prepare", feature: f }, (progress, step) => set(f, step === "download" ? { state: "downloading", progress } : { state: "loading" }));
      set(f, { state: "ready" });
    } catch (e) {
      const message = e instanceof Error ? e.message : "The Khmer model could not be started.";
      set(f, { state: "failed", message });
      throw e;
    }
  })().finally(() => delete preparing[f]);
  return preparing[f] as Promise<void>;
}

export async function forget(f: Feature) {
  await removeModel(f);
  set(f, { state: "missing" });
}

// -- free cloud -----------------------------------------------------------------------------------------------

export type CloudId = "azure" | "gemini" | "elevenlabs";
export type CloudProvider = {
  id: CloudId; name: string; company: string; tts: boolean; stt: boolean; terms: string; noncommercial: boolean;
  attribution: string; ready: boolean; reason: string | null; voices: { id: string; name: string; gender: string }[];
};
export type Cloud = { provider: CloudId; name: string; voice: string; noncommercial: boolean; attribution: string };
/** Which engine to use. No cloud means this device. */
export type Choice = Cloud | null;
export type Made = { engine: string; attribution: string; note: string };
const HERE = { engine: "On this device", attribution: "" };

/** One request to our own server. Never repeated: any failure means the work is done here instead. */
async function send(path: string, body: BodyInit, type: string): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(`/api/v1/khmer/${path}`, { method: "POST", body, headers: { "X-Requested-With": "vocal-expert", "Content-Type": type }, signal: AbortSignal.timeout(130_000) });
  } catch {
    throw new ApiError("The cloud can’t be reached.", 0);
  }
  if (r.ok) return r;
  const detail = (await r.json().catch(() => null))?.detail;
  throw new ApiError(typeof detail === "string" ? detail : "The cloud didn’t answer.", r.status);
}

async function withFallback<T>(cloud: Choice, there: (c: Cloud) => Promise<T>, here: () => Promise<T>): Promise<{ result: T } & Made> {
  let note = "";
  if (cloud) {
    try {
      return { result: await there(cloud), engine: cloud.name, attribution: cloud.attribution, note };
    } catch (e) {
      note = `${e instanceof ApiError ? e.message : `${cloud.name} didn’t work.`} Done on this device instead.`;
    }
  }
  return { result: await here(), ...HERE, note };
}

// -- reading aloud and transcribing ---------------------------------------------------------------------------

export async function speak(text: string, cloud: Choice, onProgress: (n: number) => void = () => {}) {
  const parts = sentences(text);
  if (!parts.length) throw new Error("Write some Khmer text first.");
  return withFallback(
    cloud,
    async (c) => {
      const chunks: string[] = [];
      for (const s of parts) {
        const last = chunks.at(-1);
        if (last !== undefined && last.length + s.length < 1200) chunks[chunks.length - 1] = `${last} ${s}`;
        else chunks.push(s);
      }
      const sound: Float32Array[] = [];
      for (const [i, chunk] of chunks.entries()) {
        const r = await send("speak", JSON.stringify({ provider: c.provider, voice: c.voice, text: chunk, noncommercial: c.noncommercial }), "application/json");
        sound.push((await decode(await r.arrayBuffer(), RATE)).getChannelData(0));
        onProgress((i + 1) / chunks.length);
      }
      return fromSamples(sound, RATE);
    },
    async () => {
      await prepare("tts");
      const { parts: sound, sampleRate } = await ask<{ parts: Float32Array[]; sampleRate: number }>({ type: "speak", texts: sentences(spellOut(text)) }, onProgress);
      if (!sound.length) throw new Error("The voice on this device can’t read this text. Use Khmer letters.");
      return fromSamples(sound, sampleRate);
    },
  );
}

export async function transcribe(audio: AudioBuffer, cloud: Choice, onLines: (lines: Line[], done: number) => void, stopped: () => boolean) {
  const samples = await mono16k(audio);
  const spans = findSpeech(samples);
  if (!spans.length) throw new Error("No speech was found in this recording.");
  const each = async (hear: (piece: Float32Array, start: number, end: number) => Promise<Line[]>) => {
    const lines: Line[] = [];
    onLines([], 0);
    for (const [i, { start, end }] of spans.entries()) {
      if (stopped()) break;
      lines.push(...(await hear(samples.slice(Math.round(start * 16_000), Math.round(end * 16_000)), start, end)).filter((l) => l.text));
      onLines([...lines], (i + 1) / spans.length);
    }
    if (!lines.length && !stopped()) throw new Error("No speech was understood in this recording.");
    return lines;
  };
  return withFallback(
    cloud,
    (c) =>
      each(async (piece, start, end) => {
        const query = new URLSearchParams({ provider: c.provider, noncommercial: String(c.noncommercial) });
        const heard = (await (await send(`transcribe?${query}`, wav([piece], 16_000), "audio/wav")).json()) as Line[];
        return heard.map((l) => ({ start: start + l.start, end: Math.min(end, start + l.end), text: l.text.trim() }));
      }),
    async () => {
      await prepare("stt");
      return each(async (piece, start, end) => [{ start, end, text: await ask<string>({ type: "transcribe", audio: piece }, undefined, [piece.buffer]) }]);
    },
  );
}
