// Puts the speech runtime next to the app, so Khmer works offline and nothing is loaded from a CDN.
import { cpSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import path from "node:path";

const root = path.join(import.meta.dirname, "..");
const from = path.join(root, "node_modules/onnxruntime-web");
const { version } = JSON.parse(readFileSync(path.join(from, "package.json"), "utf8"));
rmSync(path.join(root, "public/ort"), { recursive: true, force: true });
const to = path.join(root, "public/ort", version);
mkdirSync(to, { recursive: true });
for (const f of ["ort-wasm-simd-threaded.asyncify.mjs", "ort-wasm-simd-threaded.asyncify.wasm"]) cpSync(path.join(from, "dist", f), path.join(to, f));
