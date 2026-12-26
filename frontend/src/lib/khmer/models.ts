/** The Khmer models that run on the user's device: exactly which files, from where, and under which license. */

export type Feature = "tts" | "stt";
type ModelFile = { path: string; size: number; sha256?: string };
export type KhmerModel = {
  repo: string;
  revision: string;
  title: string;
  author: string;
  license: string;
  licenseUrl: string;
  credit: string;
  files: ModelFile[];
};

export const MODELS: Record<Feature, KhmerModel> = {
  tts: {
    repo: "sengtha/khmer-tts-female-v2",
    revision: "c6fde511a839c4f20cdce96e2a35735d493030d2",
    title: "Khmer TTS Female v2",
    author: "sengtha",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    credit: "Trained on the DDD-Cambodia Khmer speech corpus (CC BY-SA 4.0). VITS architecture, trained with Coqui TTS.",
    files: [
      { path: "tts_meta.json", size: 1922 },
      { path: "khmer_tts_v3.onnx", size: 114_696_756, sha256: "4a7dbd45b74892c83d95bf742d380725c977db481f0163701b519c568d206a12" },
    ],
  },
  stt: {
    repo: "sengtha/whisper-base-khmer",
    revision: "d7da9b014bec98f34074c627ee4a75421460148c",
    title: "Whisper Base Khmer",
    author: "sengtha, for iAny (E-KHMER Technology)",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    credit: "Trained on the DDD-Cambodia Khmer speech corpus and recordings from the iAny community (CC BY-SA 4.0). Based on OpenAI Whisper base (MIT).",
    files: [
      { path: "config.json", size: 1299 },
      { path: "generation_config.json", size: 3779 },
      { path: "preprocessor_config.json", size: 315 },
      { path: "tokenizer_config.json", size: 282_713 },
      { path: "tokenizer.json", size: 3_930_494 },
      { path: "onnx/encoder_model.onnx", size: 82_428_547, sha256: "85d50f3c648c051435ffaed70eac49aa28c3a629bed9136265ac192b4fde6e2d" },
      { path: "onnx/decoder_model_merged.onnx", size: 208_363_455, sha256: "c0d415e63955fa8a9a017aa2b63baa007c835abab33eaa5d322e1974f8aa9cf3" },
    ],
  },
};

export const modelSize = (f: Feature) => MODELS[f].files.reduce((n, x) => n + x.size, 0);
export const fileUrl = (m: KhmerModel, path: string) => `https://huggingface.co/${m.repo}/resolve/${m.revision}/${path}`;

const cacheName = (f: Feature) => `khmer-${f}-${MODELS[f].revision}`;

/** Browsers only keep files for pages on https or on the same computer. */
export const canStore = () => typeof caches !== "undefined";

export async function isDownloaded(f: Feature): Promise<boolean> {
  if (!canStore() || !(await caches.has(cacheName(f)))) return false;
  const cache = await caches.open(cacheName(f));
  for (const x of MODELS[f].files) if (!(await cache.match(fileUrl(MODELS[f], x.path)))) return false;
  return true;
}

export async function readFile(f: Feature, path: string): Promise<Response> {
  const hit = await (await caches.open(cacheName(f))).match(fileUrl(MODELS[f], path));
  if (!hit) throw new Error("The Khmer model is no longer on this device. Download it again.");
  return hit;
}

export async function removeModel(f: Feature) {
  await caches.delete(cacheName(f));
}

const hex = (b: ArrayBuffer) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");

/** Downloads what is missing. Finished files are kept, so trying again continues with the next one. */
export async function download(f: Feature, onProgress: (fraction: number) => void) {
  const model = MODELS[f];
  const total = modelSize(f);
  const cache = await caches.open(cacheName(f));
  let done = 0;
  for (const file of model.files) {
    const url = fileUrl(model, file.path);
    if (!(await cache.match(url))) {
      let response: Response;
      try {
        response = await fetch(url, { credentials: "omit", referrerPolicy: "no-referrer" });
      } catch {
        throw new Error("The download was interrupted. Check your connection and try again.");
      }
      if (!response.ok || !response.body) throw new Error(`Hugging Face answered with code ${response.status}. Try again in a moment.`);
      const data = new Uint8Array(file.size);
      let at = 0;
      const reader = response.body.getReader();
      try {
        for (;;) {
          const { done: end, value } = await reader.read();
          if (end) break;
          if (at + value.length > file.size) throw new RangeError();
          data.set(value, at);
          at += value.length;
          onProgress((done + at) / total);
        }
      } catch (e) {
        reader.cancel().catch(() => {});
        if (e instanceof RangeError) throw new Error("The downloaded file is not the expected one, so it was thrown away. Try again.");
        throw new Error("The download was interrupted. Check your connection and try again.");
      }
      if (at !== file.size || (file.sha256 && hex(await crypto.subtle.digest("SHA-256", data)) !== file.sha256))
        throw new Error("The downloaded file is not the expected one, so it was thrown away. Try again.");
      try {
        await cache.put(url, new Response(data, { headers: { "Content-Type": "application/octet-stream", "Content-Length": String(file.size) } }));
      } catch {
        throw new Error("There isn’t enough free space on this device for the Khmer model.");
      }
    }
    done += file.size;
    onProgress(done / total);
  }
}
