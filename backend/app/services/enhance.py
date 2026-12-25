"""Audio clean-up with FFmpeg filters, and the measurements that show whether it helped."""

import json
import re
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from .. import audio
from ..engines.local import isolate_voice


class EnhanceOptions(BaseModel):
    noise_reduction: Literal["off", "gentle", "voice"] = "gentle"
    hum: Literal["off", "50", "60"] = "off"
    wind: bool = False
    repair_clipping: bool = False
    de_ess: bool = False
    clarity: bool = False
    compress: bool = False
    trim_silence: bool = False
    loudness: Literal["off", "-23", "-16", "-14"] = "-16"


class Measurements(BaseModel):
    loudness_lufs: float | None = Field(description="Integrated loudness. None when the file is silent.")
    true_peak_db: float | None
    loudness_range: float | None
    noise_floor_db: float | None = Field(description="Level of the quietest moments.")
    signal_to_noise_db: float | None = Field(description="How far loud moments stand above the quietest ones.")
    clipped_samples: int
    duration_seconds: float
    findings: list[str]


def build_filters(o: EnhanceOptions, noise_floor: float | None = None) -> list[str]:
    f = []
    if o.repair_clipping:
        f.append("adeclip")
    if o.wind:
        f.append("highpass=f=100:poles=2")
    if o.hum != "off":
        f += [f"bandreject=f={int(o.hum) * n}:width_type=q:w=20" for n in range(1, 6)]
    if o.noise_reduction == "gentle" and noise_floor is not None:
        f.append(f"afftdn=nr=12:nf={min(max(noise_floor, -80), -20):.1f}")
    if o.de_ess:
        f.append("deesser=i=0.5")
    if o.clarity:
        f += ["equalizer=f=250:t=q:w=1:g=-2.5", "equalizer=f=3500:t=q:w=1:g=3", "highshelf=f=9000:g=1.5"]
    if o.compress:
        f.append("acompressor=threshold=-20dB:ratio=3:attack=10:release=200:makeup=1.5")
    if o.trim_silence:
        f.append(
            "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15:"
            "stop_periods=-1:stop_duration=0.8:stop_threshold=-45dB:stop_silence=0.4"
        )
    return f


def _loudnorm_stats(path: Path, prefix: str, target: str) -> dict[str, str]:
    report = audio.run_filter_report(path, f"{prefix}loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json")
    return json.loads(report[report.rindex("{") : report.rindex("}") + 1])


def _number(value: str | None) -> float | None:
    try:
        n = float(value or "")
    except ValueError:
        return None
    return round(n, 1) if abs(n) < 1000 else None  # "-inf" means silence


def _noise(path: Path) -> tuple[float | None, float | None]:
    """Level of the quietest moments, and how far the loud ones stand above it, both in dB."""
    rate, frame = 16_000, 800  # 50 ms
    samples = audio.decode_mono(path, rate)
    frames = samples[: len(samples) // frame * frame].reshape(-1, frame)
    power = (frames.astype(np.float64) ** 2).mean(axis=1)
    level = 10 * np.log10(power[power > 1e-10])  # below that is digital silence, not a noise floor
    if len(level) < 4:
        return None, None
    floor, loud = np.percentile(level, [10, 90])
    return round(float(floor), 1), round(float(loud - floor), 1)


def measure(path: Path) -> Measurements:
    loud = _loudnorm_stats(path, "", "-16")
    report = audio.run_filter_report(path, "astats=measure_perchannel=none")
    stats = dict(re.findall(r"\] ([A-Z][\w ]+?)(?: dB)?: (\S+)", report))
    peak = _number(stats.get("Peak level"))
    # "Peak count" is how often the highest level was hit, which only means clipping at full scale.
    clipped = int(float(stats.get("Peak count", 0))) if peak is not None and peak >= -0.1 else 0
    noise_floor, headroom = _noise(path)
    m = Measurements(
        loudness_lufs=_number(loud.get("input_i")), true_peak_db=_number(loud.get("input_tp")),
        loudness_range=_number(loud.get("input_lra")), noise_floor_db=noise_floor,
        signal_to_noise_db=headroom,
        clipped_samples=clipped, duration_seconds=round(audio.probe(path).duration, 2), findings=[],
    )  # fmt: skip
    if m.loudness_lufs is None or m.loudness_lufs <= -69:
        m.findings.append("This file is silent or almost silent.")
        return m
    if m.clipped_samples > 10:
        m.findings.append("Peaks hit the maximum level, so parts may sound distorted.")
    if m.loudness_lufs < -24:
        m.findings.append("It is quieter than most online platforms expect.")
    elif m.loudness_lufs > -11:
        m.findings.append("It is louder than most platforms allow and will be turned down.")
    if noise_floor is not None and noise_floor > -65 and headroom < 25:
        m.findings.append("There is steady background noise.")
    return m


def enhance(src: Path, dest: Path, fmt: str, o: EnhanceOptions, ai_generated: bool) -> None:
    if o == EnhanceOptions(noise_reduction="off", loudness="off"):
        raise audio.AudioError("Choose at least one improvement.")
    if o.noise_reduction == "voice":
        isolated = dest.with_name("isolated.wav")
        audio.write_raw_wav(isolate_voice(audio.decode_mono(src, 16_000)), 16_000, isolated)
        src = isolated
    chain = build_filters(o, _noise(src)[0])
    if o.loudness != "off":
        prefix = ",".join(chain) + "," if chain else ""
        s = _loudnorm_stats(src, prefix, o.loudness)
        if _number(s["input_i"]) is None:
            raise audio.AudioError("Nothing is left to hear after these settings. Try lighter noise reduction.")
        # Second pass with the measured values, which avoids the pumping of one-pass normalisation.
        chain.append(
            f"loudnorm=I={o.loudness}:TP=-1.5:LRA=11:measured_I={s['input_i']}:measured_TP={s['input_tp']}:"
            f"measured_LRA={s['input_lra']}:measured_thresh={s['input_thresh']}:offset={s['target_offset']}:linear=true"
        )
    # loudnorm works at 192 kHz internally, so the rate is set back explicitly.
    audio.convert(src, dest, fmt, filters=",".join(chain) or None, sample_rate=48_000, ai_generated=ai_generated)
