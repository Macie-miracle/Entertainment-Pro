"use client";

import { MonitorPlay, Pause, Play, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import { streamUrl, useApi, videoUrl } from "@/lib/api";
import { clock } from "@/lib/format";
import { Dialog, IconButton, toast } from "./ui";

type Track = { id: string; name: string; duration: number };
type Player = {
  track: Track | null;
  playing: boolean;
  time: number;
  /** Play a track, or pause it when it is already playing. */
  toggle: (t: Track) => void;
  seek: (t: Track, seconds: number) => void;
  close: () => void;
};

const Context = createContext<Player | null>(null);

export function usePlayer(): Player {
  const p = useContext(Context);
  if (!p) throw new Error("usePlayer needs a PlayerProvider");
  return p;
}

/** One player for the whole app, so moving between pages never cuts the sound. */
export function PlayerProvider({ children }: { children: ReactNode }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [track, setTrack] = useState<Track | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const current = useRef<string | null>(null);

  const start = useCallback((t: Track, at?: number) => {
    const a = audio.current;
    if (!a) return;
    if (current.current !== t.id) {
      current.current = t.id;
      a.src = streamUrl(t.id);
      setTrack(t);
      setTime(0);
    }
    if (at !== undefined) a.currentTime = at;
    a.play().catch((e: Error) => {
      // Replacing one track with another interrupts the first, which is expected.
      if (e.name !== "AbortError") toast("This file can't be played.", true);
    });
  }, []);

  const value = useMemo<Player>(
    () => ({
      track,
      playing,
      time,
      toggle: (t) => (current.current === t.id && playing ? audio.current?.pause() : start(t)),
      seek: start,
      close: () => {
        audio.current?.pause();
        audio.current?.removeAttribute("src");
        current.current = null;
        setTrack(null);
      },
    }),
    [track, playing, time, start],
  );

  return (
    <Context value={value}>
      {children}
      <audio
        ref={audio}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
      />
      {track && <Dock key={track.id} track={track} media={audio} player={value} />}
    </Context>
  );
}

function Dock({ track, media, player }: { track: Track; media: React.RefObject<HTMLAudioElement | null>; player: Player }) {
  const box = useRef<HTMLDivElement>(null);
  const { data: peaks } = useApi<number[]>(`/media/${track.id}/peaks`, { revalidateOnFocus: false });

  useEffect(() => {
    if (!box.current || !media.current || !peaks) return;
    const css = getComputedStyle(document.documentElement);
    const colors = () => ({ waveColor: css.getPropertyValue("--wave"), progressColor: css.getPropertyValue("--accent") });
    const ws = WaveSurfer.create({
      container: box.current,
      media: media.current,
      peaks: [peaks],
      duration: track.duration,
      height: 40,
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      barMinHeight: 1,
      normalize: true,
      cursorWidth: 0,
      dragToSeek: true,
      ...colors(),
    });
    const watch = new MutationObserver(() => ws.setOptions(colors()));
    watch.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => {
      watch.disconnect();
      ws.destroy();
    };
  }, [peaks, media, track.duration]);

  return (
    <section aria-label="Player" className="bg-panel border-line fixed inset-x-0 bottom-0 z-40 border-t px-3 py-2 md:px-5">
      <div className="mx-auto flex max-w-6xl items-center gap-3">
        <button
          type="button"
          aria-label={player.playing ? "Pause" : "Play"}
          className="bg-accent text-accent-ink grid size-11 shrink-0 place-items-center rounded-full"
          onClick={() => player.toggle(track)}
        >
          {player.playing ? <Pause className="size-5 fill-current" /> : <Play className="ml-0.5 size-5 fill-current" />}
        </button>
        <div className="w-28 min-w-0 shrink-0 sm:w-48">
          <p className="truncate text-sm font-medium">{track.name}</p>
          <p className="text-muted text-xs tabular-nums">
            {clock(player.time)} / {clock(track.duration)}
          </p>
        </div>
        <div className="relative min-w-0 flex-1">
          <div ref={box} aria-hidden className="h-10" />
          <input
            type="range"
            aria-label="Position"
            aria-valuetext={clock(player.time)}
            className="peer sr-only"
            min={0}
            max={track.duration}
            step={1}
            value={player.time}
            onChange={(e) => player.seek(track, Number(e.target.value))}
          />
          <div className="peer-focus-visible:outline-accent pointer-events-none absolute inset-0 rounded peer-focus-visible:outline-2" />
        </div>
        <IconButton label="Close player" onClick={player.close}>
          <X className="size-5" />
        </IconButton>
      </div>
    </section>
  );
}

export function PlayButton({ track, className = "" }: { track: Track; className?: string }) {
  const p = usePlayer();
  const on = p.playing && p.track?.id === track.id;
  return (
    <IconButton label={`${on ? "Pause" : "Play"} ${track.name}`} className={className} onClick={() => p.toggle(track)}>
      {on ? <Pause className="text-accent size-5 fill-current" /> : <Play className="text-accent size-5 fill-current" />}
    </IconButton>
  );
}

/** Opens a video made in this app and plays it. */
export function WatchButton({ track }: { track: Track }) {
  const p = usePlayer();
  const [open, setOpen] = useState(false);
  return (
    <>
      <IconButton
        label={`Watch ${track.name}`}
        onClick={() => {
          p.close();
          setOpen(true);
        }}
      >
        <MonitorPlay className="text-accent size-5" />
      </IconButton>
      <Dialog title={track.name} open={open} onClose={() => setOpen(false)}>
        <video controls autoPlay src={videoUrl(track.id)} aria-label={track.name} className="max-h-[70dvh] w-full rounded-lg bg-black" />
      </Dialog>
    </>
  );
}
