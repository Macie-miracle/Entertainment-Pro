import Link from "next/link";
import type { TranscriptSummary } from "@/lib/api";
import { clock, language, when } from "@/lib/format";

export function TranscriptList({ items }: { items: TranscriptSummary[] }) {
  if (items.length === 0) return <p className="text-muted">Finished transcripts will show up here.</p>;
  return (
    <ul className="panel divide-line divide-y">
      {items.map((t) => (
        <li key={t.id}>
          <Link href={`/transcripts/${t.id}`} className="hover:bg-sunk flex items-center gap-4 px-4 py-3">
            <span className="min-w-0 flex-1 truncate font-medium">{t.title}</span>
            <span className="text-muted text-sm">
              {language(t.language)}, {clock(t.duration_seconds)}
            </span>
            <span className="text-muted hidden text-sm sm:block">{when(t.created_at)}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
