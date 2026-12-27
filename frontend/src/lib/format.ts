import type { ProviderId } from "./api";

export const LANGUAGES: Record<string, string> = {
  km: "Khmer",
  en: "English",
  zh: "Chinese (Mandarin)",
  th: "Thai",
  vi: "Vietnamese",
  ja: "Japanese",
  ko: "Korean",
  fr: "French",
  de: "German",
  es: "Spanish",
  id: "Indonesian",
  ms: "Malay",
  hi: "Hindi",
  ar: "Arabic",
  ru: "Russian",
};
export const language = (code: string) => LANGUAGES[code] ?? code;

export const PROVIDERS: Record<ProviderId, string> = { local: "On this server", azure: "Azure AI Speech", elevenlabs: "ElevenLabs" };
export const KINDS: Record<string, string> = { tts: "Text to speech", stt: "Speech to text", enhance: "Audio clean-up", clone: "Voice cloning", design: "Voice design", change: "Voice changer", listen: "Listening test", video: "Video maker" };
export const SOURCES: Record<string, string> = { upload: "Uploaded", recording: "Recorded", tts: "Generated speech", enhance: "Cleaned up", change: "Changed voice", design: "Voice preview", video: "Made video" };
export const FORMATS = ["mp3", "wav", "aac", "flac", "ogg"] as const;

export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const mm = Math.floor(s / 60) % 60;
  const ss = String(s % 60).padStart(2, "0");
  return s >= 3600 ? `${Math.floor(s / 3600)}:${String(mm).padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}

export function bytes(n: number): string {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

/** "1.2 GB of 2.0 GB", or only what is used when nothing but the disk sets a limit. */
export const storage = (m: { used_bytes: number; quota_bytes: number | null }) => bytes(m.used_bytes) + (m.quota_bytes === null ? "" : ` of ${bytes(m.quota_bytes)}`);

export const money = (n: number) => (n > 0 && n < 0.01 ? "less than $0.01" : `$${n.toFixed(2)}`);
/** "for less than $0.01", "for about $0.25" */
export const forPrice = (n: number) => (n < 0.01 ? `for ${money(n)}` : `for about ${money(n)}`);
export const count = (n: number) => n.toLocaleString("en-US");
/** "1 file", "2 files" */
export const plural = (n: number, word: string) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;

export function when(iso: string): string {
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return d.toLocaleString("en-US", today ? { hour: "numeric", minute: "2-digit" } : { month: "short", day: "numeric", year: "numeric" });
}
