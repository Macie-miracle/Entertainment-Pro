/// <reference lib="webworker" />
// Runs the Khmer models away from the page, so it stays responsive.
import { type AutomaticSpeechRecognitionPipeline, env, pipeline } from "@huggingface/transformers";
import * as ort from "onnxruntime-web/webgpu";
import { download, type Feature, MODELS, readFile } from "./models";

export type Request =
  | { id: number; type: "prepare"; feature: Feature }
  | { id: number; type: "speak"; texts: string[] }
  | { id: number; type: "transcribe"; audio: Float32Array };
export type Reply =
  | { id: number; type: "progress"; value: number; step: "download" | "load" | "work" }
  | { id: number; type: "done"; result?: unknown }
  | { id: number; type: "failed"; message: string };

const scope = self as unknown as DedicatedWorkerGlobalScope;

const wasm = { mjs: `/ort/${ort.env.versions.web}/ort-wasm-simd-threaded.asyncify.mjs`, wasm: `/ort/${ort.env.versions.web}/ort-wasm-simd-threaded.asyncify.wasm` };
ort.env.wasm.wasmPaths = wasm;
ort.env.wasm.numThreads = scope.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;
// The tokenizer and feature extractor may only read the pinned files that were already checked and stored.
env.allowLocalModels = false;
env.useBrowserCache = false;
env.useWasmCache = false;
env.useCustomCache = true;
env.customCache = {
  match: async (request: string) => {
    // The library asks for some files without naming the version. Only the pinned one is ever stored, so it gets that.
    const file = MODELS.stt.files.find((f) => request.startsWith(`https://huggingface.co/${MODELS.stt.repo}/resolve/`) && request.endsWith(`/${f.path}`));
    return file && readFile("stt", file.path);
  },
  put: async () => {},
};
// Anything else the library asks for doesn't exist. It never reaches the network.
env.fetch = async () => new Response(null, { status: 404 });

type Meta = { vocab: string[]; add_blank: boolean; blank: string; sample_rate: number };
type Voice = { session: ort.InferenceSession; meta: Meta; ids: Map<string, number> };
let voice: Promise<Voice> | null = null;
let recognizer: Promise<AutomaticSpeechRecognitionPipeline> | null = null;

function loadVoice(): Promise<Voice> {
  voice ??= (async () => {
    const meta = (await (await readFile("tts", "tts_meta.json")).json()) as Meta;
    const model = await (await readFile("tts", "khmer_tts_v3.onnx")).arrayBuffer();
    const session = await ort.InferenceSession.create(new Uint8Array(model), { executionProviders: ["wasm"] });
    return { session, meta, ids: new Map(meta.vocab.map((c, i) => [c, i])) };
  })();
  voice.catch(() => (voice = null));
  return voice;
}

function loadRecognizer(): Promise<AutomaticSpeechRecognitionPipeline> {
  recognizer ??= pipeline("automatic-speech-recognition", MODELS.stt.repo, { revision: MODELS.stt.revision, dtype: "fp32", device: "wasm" }) as Promise<AutomaticSpeechRecognitionPipeline>;
  recognizer.catch(() => (recognizer = null));
  return recognizer;
}

/** As documented by the model: one id for each character, with a blank before, between and after them. */
function tokens(text: string, { meta, ids }: Voice): bigint[] {
  const found = [...text].flatMap((c) => ids.get(c) ?? []).map(BigInt);
  if (!meta.add_blank) return found;
  const blank = BigInt(ids.get(meta.blank) ?? 0);
  return found.length ? [blank, ...found.flatMap((i) => [i, blank])] : [];
}

async function speak(texts: string[], onProgress: (n: number) => void) {
  const v = await loadVoice();
  const parts: Float32Array[] = [];
  for (const [i, text] of texts.entries()) {
    const x = tokens(text, v);
    if (x.length) {
      const out = await v.session.run({
        x: new ort.Tensor("int64", BigInt64Array.from(x), [1, x.length]),
        x_lengths: new ort.Tensor("int64", BigInt64Array.of(BigInt(x.length)), [1]),
      });
      const y = out[v.session.outputNames[0] as string] as ort.Tensor;
      parts.push(Float32Array.from(y.data as Float32Array));
    }
    onProgress((i + 1) / texts.length);
  }
  return { parts, sampleRate: v.meta.sample_rate };
}

async function transcribe(audio: Float32Array): Promise<string> {
  const run = await loadRecognizer();
  const seconds = audio.length / 16_000;
  // Khmer needs several tokens for a letter. The limit stops the model from repeating itself on unclear sound.
  const out = await run(audio, { language: "km", task: "transcribe", max_new_tokens: Math.min(440, Math.ceil(40 + seconds * 60)) } as never);
  const text = (Array.isArray(out) ? out.map((o) => o.text).join(" ") : out.text) as string;
  return text.replaceAll("\ufffd", "").replace(/\s+/g, " ").trim();
}

const report = (id: number, step: "download" | "load" | "work") => (value: number) => scope.postMessage({ id, type: "progress", value, step } satisfies Reply);

// One thing at a time: the runtime can't run two models at once. Downloads don't have to wait.
let queue: Promise<unknown> = Promise.resolve();
function inTurn<T>(work: () => Promise<T>): Promise<T> {
  const turn = queue.then(work);
  queue = turn.catch(() => {});
  return turn;
}

async function handle(r: Request): Promise<unknown> {
  if (r.type === "speak") return inTurn(() => speak(r.texts, report(r.id, "work")));
  if (r.type === "transcribe") return inTurn(() => transcribe(r.audio));
  await download(r.feature, report(r.id, "download"));
  report(r.id, "load")(1);
  await inTurn<unknown>(r.feature === "tts" ? loadVoice : loadRecognizer);
}

scope.onmessage = async ({ data }: MessageEvent<Request>) => {
  try {
    scope.postMessage({ id: data.id, type: "done", result: await handle(data) } satisfies Reply);
  } catch (e) {
    console.warn(e);
    scope.postMessage({ id: data.id, type: "failed", message: e instanceof Error ? e.message : String(e) } satisfies Reply);
  }
};
