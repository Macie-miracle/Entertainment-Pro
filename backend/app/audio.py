"""Everything that touches FFmpeg. Uploaded files are untrusted, so inputs are restricted to plain local
media containers: without that, a crafted playlist could make FFmpeg read other files or open URLs."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_SAFE_INPUT = [
    "-protocol_whitelist", "file,pipe",
    # mov also covers MP4, M4A and 3GP; asf is WMA and WMV; mpeg is MPG and VOB.
    "-format_whitelist",
    "wav,mp3,aac,flac,ogg,mov,matroska,webm,aiff,amr,amrnb,amrwb,mpegts,avi,asf,mpeg,flv,caf,ac3,eac3,dts,au,w64,wv,ape,"
    "tta,voc,mpc,mpc8,dsf,rm,mxf",
]  # fmt: skip

FORMATS: dict[str, dict] = {
    "mp3": {"mime": "audio/mpeg", "args": ["-c:a", "libmp3lame", "-b:a", "192k"]},
    "wav": {"mime": "audio/wav", "args": ["-c:a", "pcm_s16le"]},
    "aac": {"mime": "audio/aac", "args": ["-c:a", "aac", "-b:a", "192k", "-f", "adts"]},
    "flac": {"mime": "audio/flac", "args": ["-c:a", "flac"]},
    "ogg": {"mime": "audio/ogg", "args": ["-c:a", "libvorbis", "-q:a", "6"]},
}
AI_DISCLOSURE = "AI-generated audio, created with Vocal Expert AI"


class AudioError(Exception):
    """A message that is safe to show to the user."""


@dataclass
class Probe:
    kind: str
    format: str
    duration: float
    sample_rate: int
    channels: int


def _run(cmd: list[str], timeout: float = 1800, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout, check=True)  # noqa: S603
    except subprocess.TimeoutExpired as e:
        raise AudioError("Audio processing took too long and was stopped.") from e
    except subprocess.CalledProcessError as e:
        raise AudioError("This file could not be processed. It may be damaged or in an unsupported format.") from e


def probe(path: Path) -> Probe:
    out = _run(["ffprobe", "-v", "error", *_SAFE_INPUT, "-show_format", "-show_streams", "-of", "json", str(path)], 60)
    data = json.loads(out.stdout)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise AudioError("This file has no audio track.")
    video = any(
        s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic") for s in data["streams"]
    )
    duration = float(data["format"].get("duration") or audio.get("duration") or 0)
    if duration <= 0:
        # Browser recordings (WebM) carry no duration header, so measure by decoding.
        duration = _decoded_duration(path)
    return Probe(
        kind="video" if video else "audio",
        format=data["format"]["format_name"].split(",")[0],
        duration=duration,
        sample_rate=int(audio.get("sample_rate") or 0),
        channels=int(audio.get("channels") or 1),
    )


def is_labelled_ai(path: Path) -> bool:
    """True for files this app generated, also after they were downloaded and uploaded again."""
    out = _run(["ffprobe", "-v", "error", *_SAFE_INPUT, "-show_entries", "format_tags:stream_tags", "-of", "json",
                str(path)], 60)  # fmt: skip
    return AI_DISCLOSURE in out.stdout.decode(errors="replace")


def _decoded_duration(path: Path) -> float:
    out = _run(
        ["ffmpeg", "-v", "error", *_SAFE_INPUT, "-i", str(path), "-map", "0:a:0", "-f", "null",
         "-progress", "pipe:1", "-"], 600,
    )  # fmt: skip
    times = re.findall(rb"out_time_us=(\d+)", out.stdout)
    if not times or int(times[-1]) == 0:
        raise AudioError("This file has no audio in it.")
    return int(times[-1]) / 1_000_000


def decode_mono(path: Path, sample_rate: int) -> np.ndarray:
    out = _run(
        ["ffmpeg", "-v", "error", *_SAFE_INPUT, "-i", str(path), "-map", "0:a:0", "-ac", "1",
         "-ar", str(sample_rate), "-f", "f32le", "-"]
    )  # fmt: skip
    return np.frombuffer(out.stdout, dtype=np.float32)


def decode_bytes(data: bytes, sample_rate: int) -> np.ndarray:
    """Decode a provider's audio response."""
    out = _run(
        ["ffmpeg", "-v", "error", *_SAFE_INPUT, "-i", "pipe:0", "-ac", "1", "-ar", str(sample_rate),
         "-f", "f32le", "-"], 300, data,
    )  # fmt: skip
    return np.frombuffer(out.stdout, dtype=np.float32)


def resample(samples: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst:
        return samples
    out = _run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(src), "-ac", "1", "-i", "pipe:0",
         "-ar", str(dst), "-f", "f32le", "-"], 300, samples.astype(np.float32).tobytes(),
    )  # fmt: skip
    return np.frombuffer(out.stdout, dtype=np.float32)


def _disclosure(ai_generated: bool) -> list[str]:
    return ["-metadata", f"comment={AI_DISCLOSURE}"] if ai_generated else []


def write_samples(
    samples: np.ndarray, sample_rate: int, dest: Path, fmt: str, *, pitch: float = 0, tempo: float = 1
) -> None:
    filters = []
    if pitch or tempo != 1:
        filters.append(f"rubberband=tempo={tempo:.4f}:pitch={2 ** (pitch / 12):.6f}")
    # Catches the occasional over-full-scale peak instead of clipping it.
    filters.append("alimiter=limit=0.97:level=false")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(
        ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
         "-af", ",".join(filters), "-ar", str(sample_rate), *_disclosure(True), *FORMATS[fmt]["args"], str(dest)],
        stdin=samples.astype(np.float32).tobytes(),
    )  # fmt: skip


def write_raw_wav(samples: np.ndarray, sample_rate: int, dest: Path) -> None:
    """An untouched intermediate file, in 32-bit float so nothing is rounded or limited."""
    _run(
        ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
         "-c:a", "pcm_f32le", str(dest)],
        stdin=samples.astype(np.float32).tobytes(),
    )  # fmt: skip


def convert(
    src: Path, dest: Path, fmt: str, *, filters: str | None = None, sample_rate: int | None = None,
    ai_generated: bool = False,
) -> None:  # fmt: skip
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(
        ["ffmpeg", "-v", "error", "-y", *_SAFE_INPUT, "-i", str(src), "-map", "0:a:0", "-vn",
         *(["-af", filters] if filters else []), *(["-ar", str(sample_rate)] if sample_rate else []),
         *_disclosure(ai_generated), *FORMATS[fmt]["args"], str(dest)]
    )  # fmt: skip


def run_filter_report(src: Path, filters: str) -> str:
    """Run a measuring filter and return what it logged."""
    out = _run(
        ["ffmpeg", "-hide_banner", "-nostats", *_SAFE_INPUT, "-i", str(src), "-map", "0:a:0", "-af", filters,
         "-f", "null", "-"]
    )  # fmt: skip
    return out.stderr.decode(errors="replace")
