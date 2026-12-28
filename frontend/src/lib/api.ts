import useSWR, { mutate, type SWRConfiguration } from "swr";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const BASE = "/api/v1";
const HEADERS = { "X-Requested-With": "vocal-expert" };

function toError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(detail, status);
  return new ApiError(status >= 500 ? "The server can't be reached right now. Try again in a moment." : "That didn't work. Try again.", status);
}

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(BASE + path, {
      method,
      headers: body === undefined ? HEADERS : { ...HEADERS, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("You seem to be offline. Check your connection and try again.", 0);
  }
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => null);
  if (!r.ok) throw toError(r.status, data);
  return data as T;
}

/** Fetch cannot report upload progress, so this one uses XMLHttpRequest. */
export function upload(file: File, fields: Record<string, string>, onProgress: (fraction: number) => void): Promise<Media> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const [k, v] of Object.entries(fields)) form.set(k, v);
    form.set("file", file);
    const x = new XMLHttpRequest();
    x.open("POST", `${BASE}/media`);
    x.setRequestHeader("X-Requested-With", "vocal-expert");
    x.responseType = "json";
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => (x.status === 201 ? resolve(x.response as Media) : reject(toError(x.status, x.response)));
    x.onerror = () => reject(new ApiError("The upload was interrupted. Try again.", 0));
    x.send(form);
  });
}

export async function createVideo(fields: Record<string, string>, picture: Blob | null): Promise<Job> {
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) form.set(k, v);
  if (picture) form.set("picture", picture, "picture.png");
  let r: Response;
  try {
    r = await fetch(`${BASE}/video`, { method: "POST", headers: HEADERS, body: form });
  } catch {
    throw new ApiError("You seem to be offline. Check your connection and try again.", 0);
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw toError(r.status, data);
  return data as Job;
}

export function useApi<T>(path: string | null, options?: SWRConfiguration<T, ApiError>) {
  return useSWR<T, ApiError>(path, (p: string) => api<T>(p), { shouldRetryOnError: false, ...options });
}

/** Reload everything on screen whose path starts with one of these. */
export function refresh(...prefixes: string[]) {
  return mutate((key) => typeof key === "string" && prefixes.some((p) => key.startsWith(p)));
}

export const streamUrl = (id: string) => `${BASE}/media/${id}/stream`;
export const downloadUrl = (id: string, format = "original") => `${BASE}/media/${id}/download?format=${format}`;
/** Only for videos made in this app. */
export const videoUrl = (id: string) => `${BASE}/media/${id}/video`;
export const exportUrl = (id: string, format: string) => `${BASE}/transcripts/${id}/export?format=${format}`;

export type User = { id: string; email: string; name: string; role: "user" | "admin"; is_active: boolean; cloud_budget_usd: number; created_at: string };
export type Media = {
  id: string;
  project_id: string | null;
  name: string;
  kind: "audio" | "video";
  source: "upload" | "recording" | "tts" | "enhance" | "change" | "design" | "video";
  format: string;
  size_bytes: number;
  duration_seconds: number;
  ai_generated: boolean;
  created_at: string;
};
export type MediaPage = { items: Media[]; total: number; used_bytes: number; quota_bytes: number | null };
export type Project = { id: string; name: string; description: string; created_at: string; updated_at: string; media_count: number; transcript_count: number };
export type Voice = {
  id: string;
  provider: ProviderId;
  name: string;
  languages: string[];
  locale: string;
  gender: "female" | "male" | "unspecified";
  status: "supported" | "experimental";
  license: string;
  styles: string[];
  note: string;
  /** Cloned or designed in this app. */
  custom: boolean;
  favorite: boolean;
};
export type VoiceList = { voices: Voice[]; provider_errors: Record<string, string> };
export type Measurements = {
  loudness_lufs: number | null;
  true_peak_db: number | null;
  loudness_range: number | null;
  noise_floor_db: number | null;
  signal_to_noise_db: number | null;
  clipped_samples: number;
  duration_seconds: number;
  findings: string[];
};
export type Job = {
  id: string;
  type: "tts" | "stt" | "enhance" | "clone" | "design" | "change" | "listen" | "video";
  title: string;
  status: "queued" | "running" | "succeeded" | "failed" | "canceled";
  stage: string;
  progress: number;
  result: {
    media_id?: string;
    transcript_id?: string;
    duration_seconds?: number;
    language?: string;
    voices?: { name: string; provider: ProviderId }[];
    before?: Measurements;
    after?: Measurements;
    /** Media ids of voice design previews. */
    previews?: string[];
  } | null;
  error: string | null;
  created_at: string;
};
export type CustomVoice = {
  id: string;
  kind: "clone" | "design";
  provider: ProviderId;
  status: "draft" | "ready" | "withdrawn";
  voice_key: string | null;
  name: string;
  description: string;
  speaker_name: string | null;
  statement: string | null;
  statement_language: string | null;
  speaker_token: string | null;
  checks: { samples_seconds: number; signal_to_noise_db: number | null; statement_match: number; speaker_match: number; similarity: number | null; left_out_seconds?: number; cleaned?: boolean } | null;
  created_at: string;
  consented_at: string | null;
  withdrawn_at: string | null;
  provider_copy: boolean;
};
export type Segment = { start: number; end: number; text: string; speaker?: string | null };
export type TranscriptSummary = { id: string; project_id: string | null; media_id: string | null; title: string; language: string; provider: ProviderId; duration_seconds: number; created_at: string };
export type Transcript = TranscriptSummary & { segments: Segment[] };
export type ProviderId = "local" | "azure" | "elevenlabs";
export type Provider = { id: ProviderId; name: string; is_cloud: boolean; connected: boolean; region: string | null; usd_per_1k_chars: number; usd_per_audio_hour: number };
export type Pack = { id: string; purpose: string; license: string; commercial_use: "yes" | "attribution" | "unverified"; languages: string[]; size_mb: number; installed: boolean };
export type ModelCenter = { providers: Provider[]; packs: Pack[]; languages: { code: string; name: string; local_stt: string | null }[] };
export type UsageRow = { kind: string; provider: ProviderId; requests: number; characters: number; audio_seconds: number; cost_usd: number };
export type Usage = { since: string; rows: UsageRow[]; cloud_spend_usd: number; cloud_budget_usd: number };
export type ApiKey = { id: string; name: string; prefix: string; created_at: string; last_used_at: string | null };
export type Rule = { id: string; language: string; term: string; replacement: string };
