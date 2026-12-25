import type { UsageRow } from "@/lib/api";
import { clock, count, KINDS, PROVIDERS } from "@/lib/format";

export function UsageTable({ rows }: { rows: UsageRow[] }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full min-w-xl text-sm">
        <thead>
          <tr>
            {["Tool", "Where", "Jobs", "Characters", "Audio", "Estimated cost"].map((h, i) => (
              <th key={h} scope="col" className={`px-4 py-2.5 font-semibold ${i > 1 ? "text-right" : "text-left"}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.kind + r.provider} className="border-line border-t">
              <td className="px-4 py-2.5">{KINDS[r.kind]}</td>
              <td className="px-4">{PROVIDERS[r.provider]}</td>
              <td className="px-4 text-right">{count(r.requests)}</td>
              <td className="px-4 text-right">{r.kind === "tts" ? count(r.characters) : ""}</td>
              <td className="px-4 text-right">{clock(r.audio_seconds)}</td>
              <td className="px-4 text-right">{r.provider === "local" ? "Free" : `$${r.cost_usd.toFixed(2)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
