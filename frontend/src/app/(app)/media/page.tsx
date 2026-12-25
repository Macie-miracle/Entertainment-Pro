"use client";

import { useState } from "react";
import { MediaList } from "@/components/media-list";
import { MediaPicker } from "@/components/media-picker";
import { Button, Empty, Loading, PageTitle, Select } from "@/components/ui";
import { type MediaPage as Page, useApi } from "@/lib/api";
import { bytes, plural, SOURCES } from "@/lib/format";

export default function MediaPage() {
  const [q, setQ] = useState("");
  const [source, setSource] = useState("");
  const [limit, setLimit] = useState(25);
  const { data, error } = useApi<Page>(`/media?limit=${limit}&q=${encodeURIComponent(q)}${source ? `&source=${source}` : ""}`, { keepPreviousData: true });
  return (
    <>
      <PageTitle title="Media">{data && `You're using ${bytes(data.used_bytes)} of ${bytes(data.quota_bytes)}.`}</PageTitle>
      <MediaPicker value={null} onChange={() => {}} library={false} />
      <div className="mt-8 mb-3 flex flex-wrap items-center gap-2">
        <input className="input max-w-64" placeholder="File name" aria-label="Search by file name" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="w-48" aria-label="Where it came from" value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">Everything</option>
          {Object.entries(SOURCES).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        {data && <p className="text-muted ml-auto text-sm">{plural(data.total, "file")}</p>}
      </div>
      {!data ? (
        <Loading error={error} />
      ) : data.items.length ? (
        <MediaList items={data.items} />
      ) : (
        <Empty title={q || source ? "No file matches" : "No files yet"}>{q || source ? "Try another name or show everything." : "Upload or record something, or generate speech."}</Empty>
      )}
      {data && data.total > data.items.length && limit < 100 && (
        <Button className="mt-4" onClick={() => setLimit(Math.min(100, limit + 25))}>
          Show more
        </Button>
      )}
      {data && data.total > 100 && limit >= 100 && <p className="text-muted mt-4 text-sm">Showing the newest 100. Search by name to find older files.</p>}
    </>
  );
}
