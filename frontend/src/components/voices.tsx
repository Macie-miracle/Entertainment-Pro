"use client";

import { Star } from "lucide-react";
import { useState } from "react";
import { api, refresh, useApi, type Voice, type VoiceList } from "@/lib/api";
import { LANGUAGES, language, PROVIDERS } from "@/lib/format";
import { attempt, Badge, Dialog, IconButton, Loading, Notice, Select } from "./ui";

const accents = new Intl.DisplayNames(["en"], { type: "language" });
function accent(v: Voice): string {
  if (v.locale === "multilingual") return "Many languages";
  try {
    return accents.of(v.locale) ?? v.locale;
  } catch {
    return v.locale;
  }
}

/** Voices with filters. `onPick` turns each one into a choice. */
export function VoiceBrowser({ lang, only, onPick, action }: { lang?: string; only?: (v: Voice) => boolean; onPick: (v: Voice, lang: string) => void; action: string }) {
  const { data, error } = useApi<VoiceList>("/voices", { revalidateOnFocus: false });
  const [q, setQ] = useState("");
  const [language_, setLanguage] = useState("");
  const [gender, setGender] = useState("");
  const [starred, setStarred] = useState(false);
  if (!data) return <Loading error={error} />;

  const chosen = lang ?? language_;
  const voices = only ? data.voices.filter(only) : data.voices;
  const shown = voices.filter(
    (v) =>
      (!chosen || v.languages.includes(chosen)) &&
      (!gender || v.gender === gender) &&
      (!starred || v.favorite) &&
      v.name.toLowerCase().includes(q.toLowerCase().trim()),
  );
  const available = Object.keys(LANGUAGES).filter((l) => voices.some((v) => v.languages.includes(l)));

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="input max-w-52" placeholder="Name" aria-label="Search by name" value={q} onChange={(e) => setQ(e.target.value)} />
        {!lang && (
          <Select className="w-48" aria-label="Language" value={language_} onChange={(e) => setLanguage(e.target.value)}>
            <option value="">All languages</option>
            {available.map((l) => (
              <option key={l} value={l}>
                {language(l)}
              </option>
            ))}
          </Select>
        )}
        <Select className="w-36" aria-label="Gender" value={gender} onChange={(e) => setGender(e.target.value)}>
          <option value="">Any gender</option>
          <option value="female">Female</option>
          <option value="male">Male</option>
        </Select>
        <label className="flex min-h-10 items-center gap-2 px-1 text-sm">
          <input type="checkbox" className="size-4" checked={starred} onChange={(e) => setStarred(e.target.checked)} /> Favorites
        </label>
      </div>
      {Object.values(data.provider_errors).map((e) => (
        <div key={e} className="mb-3">
          <Notice>{e}</Notice>
        </div>
      ))}
      <ul className="divide-line border-line divide-y border-y">
        {shown.slice(0, 150).map((v) => (
          <li key={v.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <IconButton
              label={v.favorite ? `Remove ${v.name} from favorites` : `Add ${v.name} to favorites`}
              aria-pressed={v.favorite}
              onClick={() =>
                attempt(async () => {
                  await api(`/voices/${encodeURIComponent(v.id)}/favorite`, v.favorite ? "DELETE" : "PUT");
                  await refresh("/voices");
                })
              }
            >
              <Star className={`size-5 ${v.favorite ? "text-accent fill-current" : "text-muted"}`} />
            </IconButton>
            <div className="min-w-0 flex-1 basis-40">
              <p className="font-medium">
                {v.name} {v.custom && <Badge tone="accent">Yours</Badge>} {v.status === "experimental" && <Badge tone="warn">Experimental</Badge>}
              </p>
              <p className="text-muted text-sm">
                {accent(v)}
                {v.gender !== "unspecified" && `, ${v.gender}`} · {PROVIDERS[v.provider]}
              </p>
              {v.note && <p className="text-warn text-sm">{v.note}</p>}
            </div>
            <button
              type="button"
              className="text-accent hover:bg-sunk min-h-10 rounded-lg px-3 text-sm font-medium"
              aria-label={`${action}: ${v.name}`}
              onClick={() => onPick(v, chosen || (v.languages.length === 1 ? (v.languages[0] ?? "en") : "en"))}
            >
              {action}
            </button>
          </li>
        ))}
      </ul>
      {shown.length === 0 && <p className="text-muted py-6">No voice matches these filters.</p>}
      {shown.length > 150 && <p className="text-muted py-3 text-sm">Showing 150 of {shown.length}. Narrow the list with a name or language.</p>}
    </div>
  );
}

export function VoiceDialog({
  open,
  onClose,
  lang,
  only,
  onPick,
}: {
  open: boolean;
  onClose: () => void;
  lang?: string;
  only?: (v: Voice) => boolean;
  onPick: (v: Voice) => void;
}) {
  return (
    <Dialog title={lang ? `${language(lang)} voices` : "Choose a voice"} open={open} onClose={onClose}>
      <VoiceBrowser
        lang={lang}
        only={only}
        action="Choose"
        onPick={(v) => {
          onPick(v);
          onClose();
        }}
      />
    </Dialog>
  );
}
