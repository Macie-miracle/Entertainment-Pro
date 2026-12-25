"use client";

import Link from "next/link";
import { useState } from "react";
import { JobProgress, useJob } from "@/components/jobs";
import { PlayButton } from "@/components/player";
import { attempt, Button, Dialog, Field, Notice, PageTitle, Select } from "@/components/ui";
import { api, type CustomVoice, type Job, type Media, type ModelCenter, refresh, useApi } from "@/lib/api";
import { money } from "@/lib/format";

const CHOICES = {
  gender: ["male", "female", "gender-neutral"],
  age: ["child", "young adult, about 20 years old", "adult, about 35 years old", "middle-aged, about 50 years old", "elderly"],
  accent: ["Cambodian", "neutral American", "British", "Thai", "Vietnamese", "Chinese"],
  depth: ["deep", "medium", "high and light"],
  tone: ["warm", "confident", "calm", "energetic", "serious", "playful"],
  style: ["commercial advertising", "documentary narration", "cinematic storytelling", "news reading", "teaching", "audiobook reading", "customer service"],
} as const;
type Key = keyof typeof CHOICES;
const LABELS: Record<Key, string> = { gender: "Gender", age: "Age", accent: "Accent", depth: "Depth", tone: "Tone", style: "Delivery" };
const TEXTS = {
  km: "សួស្តី និងសូមស្វាគមន៍មកកាន់កម្មវិធីរបស់យើង។ ថ្ងៃនេះ យើងនឹងនាំអ្នកទៅស្គាល់រឿងរ៉ាវថ្មីៗ ដែលគួរឱ្យចាប់អារម្មណ៍ អំពីប្រទេសកម្ពុជា និងប្រជាជនខ្មែរ។",
  en: "Hello, and welcome to our programme. Today we will take you on a journey through new and surprising stories about Cambodia and the people who live there.",
};
const PRICE = 0.08; // ElevenLabs, for 1,000 characters

function describe(c: Record<Key, string>): string {
  return `A ${c.tone} ${c.gender} voice, ${c.age}, with a ${c.accent} accent. The voice is ${c.depth} and clear, with studio quality, for ${c.style}.`;
}

function Preview({ id, name, onKeep }: { id: string; name: string; onKeep: () => void }) {
  const { data } = useApi<Media>(`/media/${id}`, { revalidateOnFocus: false });
  return (
    <li className="flex items-center gap-3 px-3 py-2">
      {data && <PlayButton track={{ id, name, duration: data.duration_seconds }} />}
      <span className="flex-1 font-medium">{name}</span>
      <Button size="sm" onClick={onKeep} aria-label={`Keep ${name}`}>
        Keep this voice
      </Button>
    </li>
  );
}

export default function DesignPage() {
  const { data: models } = useApi<ModelCenter>("/models");
  const [choice, setChoice] = useState<Record<Key, string>>({
    gender: "male",
    age: CHOICES.age[2],
    accent: "Cambodian",
    depth: "deep",
    tone: "confident",
    style: "commercial advertising",
  });
  const [own, setOwn] = useState<string | null>(null);
  const [language, setLanguage] = useState<keyof typeof TEXTS>("km");
  const [text, setText] = useState(TEXTS.km);
  const [jobId, setJobId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [keeping, setKeeping] = useState<string | null>(null);
  const [kept, setKept] = useState<CustomVoice | null>(null);
  const job = useJob(jobId);
  const description = own ?? describe(choice);
  const cost = Math.ceil(((text.trim().length * 3 * PRICE) / 1000) * 10_000) / 10_000;
  const connected = models?.providers.find((p) => p.id === "elevenlabs")?.connected;
  const valid = description.trim().length >= 20 && text.trim().length >= 100;

  return (
    <>
      <PageTitle title="Voice design">Describe a voice that doesn&apos;t exist yet, listen to a few versions, and keep the one you like.</PageTitle>
      {models && !connected && (
        <div className="mb-6">
          <Notice>
            Voice design runs on ElevenLabs.{" "}
            <Link href="/models" className="text-accent font-medium underline">
              Connect it in the Model center
            </Link>{" "}
            to use this page.
          </Notice>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0 space-y-5">
          <Field label="Description" hint={own === null ? "Built from the choices beside it. You can also write your own." : undefined}>
            {(id) => <textarea id={id} className="input min-h-28 py-2" maxLength={1000} value={description} onChange={(e) => setOwn(e.target.value)} />}
          </Field>
          {own !== null && (
            <button type="button" className="text-accent text-sm font-medium underline" onClick={() => setOwn(null)}>
              Use the choices again
            </button>
          )}
          <Field label="What the previews say" hint={`${text.trim().length} characters. Between 100 and 1,000 are needed.`}>
            {(id) => <textarea id={id} lang={language} className="input min-h-32 py-2 leading-relaxed" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />}
          </Field>
          <Button
            kind="primary"
            busy={busy || job?.status === "queued" || job?.status === "running"}
            disabled={!connected || !valid}
            onClick={async () => {
              setBusy(true);
              setKept(null);
              await attempt(async () => setJobId((await api<Job>("/voice-designs", "POST", { description, text, approved_cost_usd: cost })).id));
              setBusy(false);
            }}
          >
            Design for up to about {money(cost)}
          </Button>
          {jobId && <JobProgress job={job} />}
          {job?.result?.previews && (
            <section>
              <h2 className="mb-2 font-semibold">Previews</h2>
              <ul className="panel divide-line divide-y">
                {job.result.previews.map((id, i) => (
                  <Preview key={id} id={id} name={`Preview ${i + 1}`} onKeep={() => setKeeping(id)} />
                ))}
              </ul>
              <p className="text-muted mt-2 text-sm">ElevenLabs only stores previews for a while, so keep the one you like soon.</p>
            </section>
          )}
          {kept?.voice_key && (
            <p role="status">
              {kept.name} is in your voice library.{" "}
              <Link href={`/speech?voice=${encodeURIComponent(kept.voice_key)}&language=${language}`} className="text-accent font-medium underline">
                Use it now
              </Link>
            </p>
          )}
        </div>
        <section aria-label="Choices" className="space-y-5">
          {(Object.keys(CHOICES) as Key[]).map((key) => (
            <Field key={key} label={LABELS[key]}>
              {(id) => (
                <Select
                  id={id}
                  value={choice[key]}
                  onChange={(e) => {
                    setChoice({ ...choice, [key]: e.target.value });
                    setOwn(null);
                  }}
                >
                  {CHOICES[key].map((c) => (
                    <option key={c} value={c}>
                      {c.charAt(0).toUpperCase() + c.slice(1)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ))}
          <Field label="Language of the previews">
            {(id) => (
              <Select
                id={id}
                value={language}
                onChange={(e) => {
                  const next = e.target.value as keyof typeof TEXTS;
                  if (text === TEXTS[language]) setText(TEXTS[next]);
                  setLanguage(next);
                }}
              >
                <option value="km">Khmer</option>
                <option value="en">English</option>
              </Select>
            )}
          </Field>
        </section>
      </div>
      <Dialog title="Keep this voice" open={keeping !== null} onClose={() => setKeeping(null)}>
        <form
          className="space-y-5"
          onSubmit={async (e) => {
            e.preventDefault();
            const name = new FormData(e.currentTarget).get("name");
            const gender = choice.gender === "gender-neutral" || own !== null ? "unspecified" : choice.gender;
            await attempt(async () => {
              setKept(await api<CustomVoice>("/custom-voices/designs", "POST", { media_id: keeping, name, gender }));
              setKeeping(null);
              await refresh("/voices", "/custom-voices");
            });
          }}
        >
          <Field label="Name">{(id) => <input id={id} name="name" className="input" required maxLength={80} />}</Field>
          <Button type="submit" kind="primary">
            Save voice
          </Button>
        </form>
      </Dialog>
    </>
  );
}
