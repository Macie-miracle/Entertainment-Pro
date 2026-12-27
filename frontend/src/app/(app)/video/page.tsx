"use client";

import { ImagePlus, X } from "lucide-react";
import { useRef, useState } from "react";
import { JobList } from "@/components/jobs";
import { useBlobUrl } from "@/components/khmer/clip";
import { MediaPicker } from "@/components/media-picker";
import { attempt, Button, Field, IconButton, PageTitle, Select, toast } from "@/components/ui";
import { createVideo, type Media, refresh } from "@/lib/api";
import { clock } from "@/lib/format";

const SHAPES = { landscape: "Wide, 16:9 (YouTube)", portrait: "Tall, 9:16 (TikTok, Reels)", square: "Square, 1:1" };
const RATIOS = { landscape: "aspect-video", portrait: "aspect-[9/16]", square: "aspect-square" };
type Shape = keyof typeof SHAPES;

/** Any picture the browser can open, the right way up and no larger than the video needs. */
async function prepare(file: File): Promise<Blob> {
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, 1920 / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  canvas.getContext("2d")?.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  // PNG keeps see-through parts, so the chosen color shows there.
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error())), "image/png"));
}

export default function VideoPage() {
  const input = useRef<HTMLInputElement>(null);
  const [media, setMedia] = useState<Media | null>(null);
  const [picture, setPicture] = useState<Blob | null>(null);
  const [shape, setShape] = useState<Shape>("landscape");
  const [color, setColor] = useState("#1b1b1f");
  const [waveform, setWaveform] = useState(true);
  const [busy, setBusy] = useState(false);
  const url = useBlobUrl(picture);

  return (
    <>
      <PageTitle title="Video maker">Turn a sound into an MP4 with your picture and a moving waveform. It is free, and the video is as long as the sound.</PageTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_19rem]">
        <div className="min-w-0 space-y-4">
          <MediaPicker value={media} onChange={setMedia} />
          <div className="panel p-4">
            <p className="mb-3 text-sm font-medium">Preview</p>
            <div className={`relative mx-auto max-h-96 max-w-full overflow-hidden rounded-lg ${RATIOS[shape]}`} style={{ backgroundColor: color }}>
              {url && <img src={url} alt="Your picture" className="absolute inset-0 size-full object-contain" />}
              {waveform && (
                <div className="absolute inset-x-0 bottom-0 grid h-1/4 place-items-center bg-black/40" aria-hidden>
                  <svg viewBox="0 0 240 40" preserveAspectRatio="none" className="h-1/2 w-full">
                    {Array.from({ length: 60 }, (_, i) => {
                      const h = 4 + 32 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.23));
                      return <rect key={i} x={i * 4} y={20 - h / 2} width={3} height={h} fill="#fff" />;
                    })}
                  </svg>
                </div>
              )}
            </div>
          </div>
          <Button
            kind="primary"
            busy={busy}
            disabled={!media}
            onClick={async () => {
              if (!media) return;
              setBusy(true);
              await attempt(async () => {
                await createVideo({ media_id: media.id, shape, color, waveform: String(waveform) }, picture);
                await refresh("/jobs?");
              }, "Your video is being made.");
              setBusy(false);
            }}
          >
            {media ? `Make video (${clock(media.duration_seconds)})` : "Make video"}
          </Button>
        </div>
        <section aria-label="Video settings" className="space-y-5">
          <div>
            <p className="mb-1.5 text-sm font-medium">Picture</p>
            <input
              ref={input}
              type="file"
              accept="image/*"
              className="hidden"
              aria-label="Picture file"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file) return;
                try {
                  setPicture(await prepare(file));
                } catch {
                  toast("This picture can't be opened. Try a JPG, PNG or WebP file.", true);
                }
              }}
            />
            <div className="flex items-center gap-2">
              <Button onClick={() => input.current?.click()}>
                <ImagePlus className="size-4" aria-hidden /> {picture ? "Change picture" : "Add a picture"}
              </Button>
              {picture && (
                <IconButton label="Remove picture" onClick={() => setPicture(null)}>
                  <X className="size-5" />
                </IconButton>
              )}
            </div>
          </div>
          <Field label="Shape">
            {(id) => (
              <Select id={id} value={shape} onChange={(e) => setShape(e.target.value as Shape)}>
                {Object.entries(SHAPES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Background color">{(id) => <input id={id} type="color" className="border-edge h-10 w-full rounded-lg border p-1" value={color} onChange={(e) => setColor(e.target.value)} />}</Field>
          <label className="flex items-center gap-3">
            <input type="checkbox" className="size-4" checked={waveform} onChange={(e) => setWaveform(e.target.checked)} /> Show a moving waveform
          </label>
        </section>
      </div>
      <section className="mt-10">
        <h2 className="mb-3 text-lg font-semibold">Recent videos</h2>
        <JobList type="video" empty="Videos you make will show up here." />
      </section>
    </>
  );
}
