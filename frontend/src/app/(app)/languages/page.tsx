"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { EnginePicker, type Engines, NO_CLOUD, Readiness } from "@/components/khmer/engines";
import { SoundPanel } from "@/components/khmer/sound";
import { SpeakPanel } from "@/components/khmer/speak";
import { TranscribePanel } from "@/components/khmer/transcribe";
import { PageTitle } from "@/components/ui";
import type { Clip } from "@/components/khmer/clip";
import { checkDownloads } from "@/lib/khmer/engine";
import { MODELS } from "@/lib/khmer/models";

const TABS = [
  { id: "speak", label: "Read aloud" },
  { id: "transcribe", label: "Transcribe" },
  { id: "sound", label: "Edit sound" },
] as const;
type Tab = (typeof TABS)[number]["id"];

export default function LanguagesPage() {
  const [tab, setTab] = useState<Tab>("speak");
  const [engines, setEngines] = useState<Engines>(NO_CLOUD);
  // One recording, shared by the last two tabs, so nothing has to be imported twice.
  const [clip, setClip] = useState<Clip | null>(null);
  const tabs = useRef<Record<string, HTMLButtonElement | null>>({});
  useEffect(() => {
    checkDownloads();
  }, []);

  const move = (by: number) => {
    const to = TABS[(TABS.findIndex((t) => t.id === tab) + by + TABS.length) % TABS.length] as (typeof TABS)[number];
    setTab(to.id);
    tabs.current[to.id]?.focus();
  };
  const edit = (c: Clip) => {
    setClip(c);
    setTab("sound");
  };

  return (
    <>
      <PageTitle title="Languages">
        Khmer (<span lang="km">ភាសាខ្មែរ</span>, km-KH) reads aloud, transcribes and edits sound on this device. It is free and needs no key or provider account.
      </PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="min-w-0">
          <div role="tablist" aria-label="Khmer tools" className="border-line mb-5 flex gap-1 border-b">
            {TABS.map((t) => (
              <button
                key={t.id}
                ref={(e) => {
                  tabs.current[t.id] = e;
                }}
                type="button"
                role="tab"
                id={`tab-${t.id}`}
                aria-controls={`panel-${t.id}`}
                aria-selected={tab === t.id}
                tabIndex={tab === t.id ? 0 : -1}
                onClick={() => setTab(t.id)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowRight") move(1);
                  if (e.key === "ArrowLeft") move(-1);
                }}
                className={`-mb-px min-h-11 border-b-2 px-3 font-medium ${tab === t.id ? "border-accent text-accent" : "text-muted hover:text-ink border-transparent"}`}
              >
                {t.label}
              </button>
            ))}
          </div>
          {/* All three stay in place, so switching never loses what someone typed, recorded or is waiting for. */}
          <div role="tabpanel" id="panel-speak" aria-labelledby="tab-speak" hidden={tab !== "speak"}>
            <SpeakPanel engines={engines} onEdit={edit} />
          </div>
          <div role="tabpanel" id="panel-transcribe" aria-labelledby="tab-transcribe" hidden={tab !== "transcribe"}>
            <TranscribePanel engines={engines} clip={clip} onClip={setClip} onEdit={edit} />
          </div>
          <div role="tabpanel" id="panel-sound" aria-labelledby="tab-sound" hidden={tab !== "sound"}>
            <SoundPanel
              clip={clip}
              onClip={setClip}
              onTranscribe={(c) => {
                setClip(c);
                setTab("transcribe");
              }}
            />
          </div>
        </div>
        <aside aria-label="Khmer engines" className="space-y-6">
          <Readiness engines={engines} />
          <EnginePicker value={engines} onChange={setEngines} />
        </aside>
      </div>
      <section className="mt-12">
        <h2 className="mb-2 text-lg font-semibold">Models and credits</h2>
        <ul className="text-muted max-w-[75ch] space-y-3 text-sm">
          {Object.values(MODELS).map((m) => (
            <li key={m.repo}>
              <a href={`https://huggingface.co/${m.repo}/tree/${m.revision}`} target="_blank" rel="noreferrer" className="text-accent font-medium underline">
                {m.title}
              </a>{" "}
              by {m.author}, version {m.revision.slice(0, 7)}, licensed under{" "}
              <a href={m.licenseUrl} target="_blank" rel="noreferrer" className="text-accent underline">
                {m.license}
              </a>
              . {m.credit} Used unchanged. If you share an adapted version of the model, use the same license.
            </li>
          ))}
          <li>The sound effects are made on your device, so they are free to use.</li>
        </ul>
        <p className="text-muted mt-6 text-sm">
          Looking for another language? The{" "}
          <Link href="/models" className="text-accent font-medium underline">
            Model center
          </Link>{" "}
          shows what works for each one.
        </p>
      </section>
    </>
  );
}
