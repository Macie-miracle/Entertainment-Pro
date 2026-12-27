/** Everything done to sound on the user's device: reading files, finding speech, editing, effects and WAV files. */

export const RATE = 44_100;
export const LONGEST_MINUTES = 30;

/** Reads an audio file, or the sound of a video, at the given rate. Works without a microphone or a network. */
export async function decode(data: ArrayBuffer, rate = RATE): Promise<AudioBuffer> {
  let audio: AudioBuffer;
  try {
    audio = await new OfflineAudioContext(1, 1, rate).decodeAudioData(data);
  } catch {
    throw new Error("This file can’t be read. Try WAV, MP3, M4A, OGG or WebM.");
  }
  if (audio.duration > LONGEST_MINUTES * 60) throw new Error(`This file is longer than ${LONGEST_MINUTES} minutes. Trim it first.`);
  return audio;
}

/** Nothing to hear yet: the start for a sound made only of effects. */
export const silence = (seconds: number) => new AudioBuffer({ length: Math.ceil(seconds * RATE), numberOfChannels: 1, sampleRate: RATE });

export function fromSamples(parts: Float32Array[], rate: number, pause = 0.25): AudioBuffer {
  const gap = Math.round(pause * rate);
  const length = parts.reduce((n, p) => n + p.length, 0) + gap * Math.max(0, parts.length - 1);
  const audio = new AudioBuffer({ length: Math.max(1, length), numberOfChannels: 1, sampleRate: rate });
  let at = 0;
  for (const p of parts) {
    audio.getChannelData(0).set(p, at);
    at += p.length + gap;
  }
  return audio;
}

export async function mono16k(audio: AudioBuffer): Promise<Float32Array> {
  const ctx = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * 16_000)), 16_000);
  const source = ctx.createBufferSource();
  source.buffer = audio;
  source.connect(ctx.destination);
  source.start();
  return (await ctx.startRendering()).getChannelData(0);
}

export function wav(channels: Float32Array[], rate: number): Blob {
  const n = channels[0]?.length ?? 0;
  const block = channels.length * 2;
  const view = new DataView(new ArrayBuffer(44 + n * block));
  const write = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  write(0, "RIFF");
  view.setUint32(4, 36 + n * block, true);
  write(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, channels.length, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * block, true);
  view.setUint16(32, block, true);
  view.setUint16(34, 16, true);
  write(36, "data");
  view.setUint32(40, n * block, true);
  for (let i = 0, at = 44; i < n; i++)
    for (const c of channels) {
      const s = Math.max(-1, Math.min(1, c[i] ?? 0));
      view.setInt16(at, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      at += 2;
    }
  return new Blob([view.buffer as ArrayBuffer], { type: "audio/wav" });
}

export const toWav = (a: AudioBuffer) => wav(Array.from({ length: a.numberOfChannels }, (_, i) => a.getChannelData(i)), a.sampleRate);

// -- finding speech -------------------------------------------------------------------------------------------

export type Span = { start: number; end: number };
const FRAME = 0.02;

/**
 * Where someone speaks, in seconds. Subtitles use these times, so they come from the sound itself.
 * Speech is what stands clearly above the background; spans end at pauses and never last longer than `longest`.
 */
export function findSpeech(samples: Float32Array, rate = 16_000, longest = 10): Span[] {
  const size = Math.round(FRAME * rate);
  const levels: number[] = [];
  for (let i = 0; i + size <= samples.length; i += size) {
    let sum = 0;
    for (let j = i; j < i + size; j++) sum += (samples[j] as number) ** 2;
    levels.push(10 * Math.log10(sum / size + 1e-10));
  }
  if (!levels.length) return [];
  const sorted = [...levels].sort((a, b) => a - b);
  const at = (q: number) => sorted[Math.floor(q * (sorted.length - 1))] as number;
  const loud = at(0.95);
  if (loud < -55) return []; // silence
  // Without pauses the quietest part is speech too, so the limit also stays well below the loud parts.
  const limit = Math.max(-60, Math.min(at(0.1) + 9, loud - 18));

  const frames = (s: number) => Math.round(s / FRAME);
  const runs: [number, number][] = [];
  levels.forEach((level, i) => {
    if (level < limit) return;
    const last = runs.at(-1);
    if (last && i - last[1] <= frames(0.35)) last[1] = i + 1;
    else runs.push([i, i + 1]);
  });

  const spans: [number, number][] = [];
  for (let [a, b] of runs.filter(([a, b]) => b - a >= frames(0.12))) {
    while (b - a > frames(longest)) {
      // Cut a long stretch at its quietest moment.
      let cut = a + frames(longest * 0.5);
      for (let i = cut; i < a + frames(longest); i++) if ((levels[i] as number) < (levels[cut] as number)) cut = i;
      spans.push([a, cut]);
      a = cut;
    }
    spans.push([a, b]);
  }
  const end = samples.length / rate;
  return spans.map(([a, b], i) => ({
    // A little room on both sides, without running into the neighbours.
    start: Math.max(0, i ? ((spans[i - 1] as [number, number])[1] * FRAME + a * FRAME) / 2 : 0, a * FRAME - 0.12),
    end: Math.min(end, i + 1 < spans.length ? (b * FRAME + (spans[i + 1] as [number, number])[0] * FRAME) / 2 : end, b * FRAME + 0.16),
  }));
}

// -- sound effects --------------------------------------------------------------------------------------------

export const EFFECTS = {
  rain: { km: "សំឡេងភ្លៀង", en: "rain", loop: true },
  bell: { km: "សំឡេងកណ្ដឹង", en: "bell", loop: false },
  thunder: { km: "សំឡេងផ្គរលាន់", en: "thunder", loop: false },
  wind: { km: "សំឡេងខ្យល់", en: "wind", loop: true },
  waves: { km: "សំឡេងរលកសមុទ្រ", en: "sea waves", loop: true },
  applause: { km: "សំឡេងទះដៃ", en: "applause", loop: false },
} as const;
export type EffectId = keyof typeof EFFECTS;

function noise(ctx: BaseAudioContext, seconds: number): AudioBufferSourceNode {
  const buffer = ctx.createBuffer(1, Math.ceil(seconds * ctx.sampleRate), ctx.sampleRate);
  const d = buffer.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  return source;
}

/** Makes an effect from scratch, so there is nothing to download and no one else's recording to license. */
export async function effect(id: EffectId, seconds: number): Promise<AudioBuffer> {
  const length = EFFECTS[id].loop ? Math.max(1, seconds) : { bell: 4, thunder: 5, applause: 4 }[id as "bell" | "thunder" | "applause"];
  const ctx = new OfflineAudioContext(1, Math.ceil(length * RATE), RATE);
  const out = ctx.createGain();
  out.connect(ctx.destination);
  const filtered = (type: BiquadFilterType, frequency: number, q = 0.7) => {
    const source = noise(ctx, length);
    const filter = new BiquadFilterNode(ctx, { type, frequency, Q: q });
    const gain = ctx.createGain();
    source.connect(filter).connect(gain).connect(out);
    source.start();
    return { filter, gain };
  };
  if (id === "bell") {
    for (const [ratio, level, fade] of [[0.5, 0.25, 4], [1, 0.4, 3.4], [1.19, 0.2, 2.6], [1.56, 0.15, 2], [2, 0.2, 1.6], [2.66, 0.1, 1], [3.76, 0.06, 0.6]] as const) {
      const tone = new OscillatorNode(ctx, { frequency: 660 * ratio });
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0, 0);
      gain.gain.linearRampToValueAtTime(level, 0.004);
      gain.gain.exponentialRampToValueAtTime(0.0001, fade);
      tone.connect(gain).connect(out);
      tone.start();
    }
  } else if (id === "rain") {
    filtered("highpass", 1200).gain.gain.value = 0.16;
    filtered("bandpass", 500, 0.5).gain.gain.value = 0.12;
  } else if (id === "wind" || id === "waves") {
    const { filter, gain } = filtered(id === "wind" ? "bandpass" : "lowpass", 500, id === "wind" ? 2 : 0.7);
    const every = id === "wind" ? 1.3 : 3.2;
    gain.gain.setValueAtTime(0.15, 0);
    for (let t = every, up = true; t < length + every; t += every, up = !up) {
      gain.gain.linearRampToValueAtTime(up ? 0.5 : 0.12, t);
      filter.frequency.linearRampToValueAtTime(up ? 1100 : 350, t);
    }
  } else if (id === "thunder") {
    const { gain } = filtered("lowpass", 140);
    gain.gain.setValueAtTime(0, 0);
    for (const [t, v] of [[0.08, 2.4], [0.5, 0.9], [0.8, 1.8], [1.6, 0.7], [2, 1.1], [5, 0.001]] as const) gain.gain.linearRampToValueAtTime(v, t);
  } else {
    // Many separate claps from a small crowd, which thins out at the end.
    for (let i = 0; i < 260; i++) {
      const t = Math.random() ** 1.3 * (length - 0.2);
      const clap = noise(ctx, 0.05);
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.1 + Math.random() * 0.25, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.04);
      clap.connect(new BiquadFilterNode(ctx, { type: "bandpass", frequency: 900 + Math.random() * 1400, Q: 1.2 })).connect(gain).connect(out);
      clap.start(t);
    }
  }
  return ctx.startRendering();
}

export type Placed = { key: number; id: EffectId; at: number; volume: number };
export type Edit = { start: number; end: number; volume: number; effects: Placed[] };

/** Trims, changes the volume and mixes in the effects. The original is never changed. */
export async function render(audio: AudioBuffer, edit: Edit): Promise<AudioBuffer> {
  const seconds = Math.max(0.05, edit.end - edit.start);
  const ctx = new OfflineAudioContext(audio.numberOfChannels, Math.ceil(seconds * RATE), RATE);
  const add = (buffer: AudioBuffer, volume: number, when: number, offset = 0) => {
    const source = new AudioBufferSourceNode(ctx, { buffer });
    source.connect(new GainNode(ctx, { gain: volume })).connect(ctx.destination);
    source.start(when, offset, seconds - when);
  };
  add(audio, edit.volume, 0, edit.start);
  for (const e of edit.effects) if (e.at < seconds) add(await effect(e.id, seconds - e.at), e.volume, e.at);
  const mixed = await ctx.startRendering();
  // Louder sound and added effects can pass full volume, which would crackle. Then everything is turned down together.
  const channels = Array.from({ length: mixed.numberOfChannels }, (_, c) => mixed.getChannelData(c));
  let peak = 0;
  for (const c of channels) for (const v of c) peak = Math.max(peak, Math.abs(v));
  if (peak > 0.99) for (const c of channels) for (let j = 0; j < c.length; j++) c[j] = ((c[j] as number) * 0.99) / peak;
  return mixed;
}
