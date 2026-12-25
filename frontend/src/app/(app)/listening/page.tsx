"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { JobProgress, useJob } from "@/components/jobs";
import { attempt, Badge, Button, Confirm, Empty, Loading, Notice, PageTitle } from "@/components/ui";
import { VoiceDialog } from "@/components/voices";
import { api, type Job, type ProviderId, refresh, useApi, type User, type Voice, type VoiceList } from "@/lib/api";
import { forPrice, plural, PROVIDERS, when } from "@/lib/format";

type Results = {
  native_raters: number;
  sentences_rated: number;
  read_correctly: number | null;
  naturalness: number | null;
  topics: { topic: string; ratings: number; read_correctly: number }[];
};
type Test = { id: string; created_at: string; ready: boolean; total: number; rated_by_me: number; voice_name: string | null; provider: ProviderId | null; results: Results | null };
type Sentence = { number: number; topic: string; text: string; reading: string; read_correctly: boolean | null; naturalness: number | null };
const SCORES = ["Robotic", "Unnatural", "Acceptable", "Natural", "Like a person"];

export default function ListeningPage() {
  const { data: user } = useApi<User>("/me");
  const { data: tests, error } = useApi<Test[]>("/listening-tests");
  const [open, setOpen] = useState<string | null>(null);
  if (!tests || !user) return <Loading error={error} />;
  const admin = user.role === "admin";
  if (open) return <Rate testId={open} onClose={() => setOpen(null)} />;
  return (
    <>
      <PageTitle title="Khmer listening test">
        Native speakers listen to 50 fixed sentences and judge each one. It shows which Khmer voice reads best, and where it goes wrong.
      </PageTitle>
      {admin && <NewTest />}
      {tests.length === 0 ? (
        <Empty title="No test yet">{admin ? "Choose a Khmer voice above to make one." : "An administrator can make one from any Khmer voice."}</Empty>
      ) : (
        <ul className="space-y-4">
          {tests.map((t, i) => (
            <li key={t.id} className="panel p-4">
              <div className="flex flex-wrap items-center gap-3">
                <div className="min-w-0 flex-1 basis-56">
                  <h2 className="font-semibold">
                    {t.voice_name ? `${t.voice_name}${t.provider ? `, ${PROVIDERS[t.provider]}` : ""}` : `Test ${tests.length - i}`} {!t.ready && <Badge tone="warn">Not finished</Badge>}
                  </h2>
                  <p className="text-muted text-sm">
                    {when(t.created_at)}. You rated {t.rated_by_me} of {t.total}.
                    {!t.voice_name && " The voice is named once you have rated them all."}
                  </p>
                </div>
                {t.ready && (
                  <Button kind={t.rated_by_me < t.total ? "primary" : "plain"} onClick={() => setOpen(t.id)}>
                    {t.rated_by_me === 0 ? "Start rating" : t.rated_by_me < t.total ? "Continue rating" : "Change my ratings"}
                  </Button>
                )}
                {admin && (
                  <Confirm
                    title="Delete this test?"
                    body="Its audio and everyone's ratings are deleted. This can't be undone."
                    action="Delete test"
                    onConfirm={async () => {
                      await api(`/listening-tests/${t.id}`, "DELETE");
                      await refresh("/listening-tests");
                    }}
                    trigger={(show) => <Button onClick={show}>Delete</Button>}
                  />
                )}
              </div>
              {t.results && t.ready && <Scores r={t.results} total={t.total} />}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Scores({ r, total }: { r: Results; total: number }) {
  if (r.native_raters === 0) return <p className="text-muted mt-3 text-sm">No native speaker has rated it yet.</p>;
  return (
    <div className="border-line mt-4 border-t pt-4">
      <p>
        <strong>{Math.round((r.read_correctly ?? 0) * 100)}%</strong> read correctly, naturalness <strong>{r.naturalness?.toFixed(1)}</strong> of 5.{" "}
        <span className="text-muted">
          From {plural(r.native_raters, "native speaker")}, {r.sentences_rated} of {total} sentences.
        </span>
      </p>
      <dl className="mt-3 grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
        {r.topics.map((t) => (
          <div key={t.topic} className="flex justify-between">
            <dt className="text-muted">{t.topic}</dt>
            <dd>{Math.round(t.read_correctly * 100)}% correct</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function NewTest() {
  const { data: voices } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  const [voice, setVoice] = useState<Voice | null>(null);
  const [cost, setCost] = useState<number | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  useEffect(() => {
    if (job?.status === "succeeded") refresh("/listening-tests");
  }, [job?.status]);
  if (!voices) return null;
  if (!voices.voices.some((v) => v.languages.includes("km")))
    return (
      <div className="mb-6">
        <Notice>
          A test needs a Khmer voice from Azure AI Speech or ElevenLabs.{" "}
          <Link href="/models" className="text-accent font-medium underline">
            Connect one in the Model center
          </Link>
        </Notice>
      </div>
    );
  return (
    <div className="panel mb-6 space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 basis-48">{voice ? `${voice.name}, ${PROVIDERS[voice.provider]}` : "Make a new test"}</p>
        <Button onClick={() => setChoosing(true)}>Choose a Khmer voice</Button>
        {voice && cost !== null && (
          <Button
            kind="primary"
            onClick={() =>
              attempt(async () => {
                setJobId((await api<Job>("/listening-tests", "POST", { voice_id: voice.id, approved_cost_usd: cost })).id);
                setVoice(null);
                await refresh("/listening-tests");
              })
            }
          >
            Make the test {forPrice(cost)}
          </Button>
        )}
      </div>
      {jobId && <JobProgress job={job} />}
      <VoiceDialog
        open={choosing}
        onClose={() => setChoosing(false)}
        lang="km"
        onPick={(v) => {
          setVoice(v);
          setCost(null);
          attempt(async () => setCost((await api<{ cost_usd: number }>("/listening-tests/estimate", "POST", { voice_id: v.id })).cost_usd));
        }}
      />
    </div>
  );
}

function Rate({ testId, onClose }: { testId: string; onClose: () => void }) {
  const { data, error, mutate } = useApi<Sentence[]>(`/listening-tests/${testId}/sentences`, { revalidateOnFocus: false });
  const [at, setAt] = useState<number | null>(null);
  const [native, setNative] = useState<boolean | null>(null);
  const [correct, setCorrect] = useState<boolean | null>(null);
  const first = data ? data.findIndex((s) => s.naturalness === null) : -1;
  const index = at ?? Math.max(first, 0);
  const s = data?.[index];
  useEffect(() => setCorrect(s?.read_correctly ?? null), [s?.number, s?.read_correctly]);

  const leave = () => {
    refresh("/listening-tests");
    onClose();
  };
  if (!data || !s) return <Loading error={error} />;
  if (native === null)
    return (
      <>
        <PageTitle title="Before you start">Use headphones in a quiet place. You can stop at any time and go on later.</PageTitle>
        <p className="mb-4 font-medium">Is Khmer your native language?</p>
        <div className="flex gap-2">
          <Button onClick={() => setNative(true)}>Yes</Button>
          <Button onClick={() => setNative(false)}>No</Button>
        </div>
        <p className="text-muted mt-4 text-sm">Everyone can take part. Only the ratings of native speakers count in the results.</p>
      </>
    );

  async function save(naturalness: number) {
    if (!s || !data || correct === null) return;
    const ok = await attempt(() => api(`/listening-tests/${testId}/sentences/${s.number}/rating`, "PUT", { read_correctly: correct, naturalness, native_speaker: native }));
    if (!ok) return;
    await mutate(
      data.map((x) => (x.number === s.number ? { ...x, read_correctly: correct, naturalness } : x)),
      { revalidate: false },
    );
    if (index + 1 < data.length) setAt(index + 1);
    else leave();
  }

  return (
    <>
      <PageTitle title={`Sentence ${index + 1} of ${data.length}`} actions={<Button onClick={leave}>Stop for now</Button>}>
        {s.topic}
      </PageTitle>
      <progress className="mb-6 h-1.5 w-full" value={(index + 1) / data.length} aria-label="Position in the test" />
      <div className="max-w-2xl space-y-6">
        <audio key={s.number} controls autoPlay className="w-full" src={`/api/v1/listening-tests/${testId}/sentences/${s.number}/audio`} aria-label="Listen to the sentence" />
        <p lang="km" className="text-2xl leading-relaxed">
          {s.text}
        </p>
        {s.reading !== s.text && (
          <p lang="km" className="text-muted leading-relaxed">
            {s.reading}
          </p>
        )}
        <fieldset>
          <legend className="mb-2 font-medium">Was every word read correctly?</legend>
          <div className="flex gap-2">
            {[true, false].map((v) => (
              <Button key={String(v)} kind={correct === v ? "primary" : "plain"} aria-pressed={correct === v} onClick={() => setCorrect(v)}>
                {v ? "Yes, all of it" : "No, something is wrong"}
              </Button>
            ))}
          </div>
        </fieldset>
        <fieldset disabled={correct === null}>
          <legend className="mb-2 font-medium">How natural does it sound?</legend>
          <div className="flex flex-wrap gap-2">
            {SCORES.map((label, i) => (
              <Button key={label} kind={s.naturalness === i + 1 ? "primary" : "plain"} disabled={correct === null} onClick={() => save(i + 1)}>
                {i + 1}. {label}
              </Button>
            ))}
          </div>
        </fieldset>
        {index > 0 && <Button onClick={() => setAt(index - 1)}>Back to the last sentence</Button>}
      </div>
    </>
  );
}
