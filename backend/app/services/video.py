"""Makes a video from a sound: a picture or a plain color, with or without a moving waveform, as MP4."""

import subprocess
from collections.abc import Callable
from pathlib import Path

from .. import audio

SIZES = {"landscape": (1920, 1080), "portrait": (1080, 1920), "square": (1080, 1080)}
FPS = 25


def make_frame(dest: Path, shape: str, color: str, picture: bytes | None = None) -> None:
    """The still behind the waveform. The whole picture is shown, with the color around it. `color` is RRGGBB."""
    w, h = SIZES[shape]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if picture is None:
        cmd = ["-f", "lavfi", "-i", f"color=0x{color}:s={w}x{h}"]
    else:
        # Uploads are untrusted: only plain pictures, and none that unpack to an enormous size.
        cmd = ["-protocol_whitelist", "pipe", "-format_whitelist", "png_pipe,jpeg_pipe,webp_pipe",
               "-max_pixels", "60000000", "-i", "pipe:0", "-filter_complex",
               f"color=0x{color}:s={w}x{h}[back];[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease[front];"
               "[back][front]overlay=(W-w)/2:(H-h)/2:format=auto"]  # fmt: skip
    try:
        audio.run(["ffmpeg", "-v", "error", "-y", *cmd, "-frames:v", "1", "-pix_fmt", "rgb24", str(dest)], 60, picture)
    except audio.AudioError:
        raise audio.AudioError("This picture can't be used. Try a JPG, PNG or WebP file.") from None


def render(
    sound: Path, frame: Path, dest: Path, *, shape: str, seconds: float, waveform: bool, ai_generated: bool,
    on_progress: Callable[[float], None],
) -> None:  # fmt: skip
    """`on_progress` gets the share that is done. Whatever it raises stops the work, which is how jobs are canceled."""
    # The still is prepared once and repeated, which is several times faster than reading it for every frame.
    still = f"format=yuv420p,loop=loop=-1:size=1,setpts=N/{FPS}/TB"
    w, h = SIZES[shape]
    if waveform:
        graph = (
            f"[0:v]drawbox=y=ih*3/4:h=ih/4:c=black@0.4:t=fill,{still}[back];"
            f"[1:a:0]aformat=channel_layouts=mono,showwaves=s=960x108:mode=cline:rate={FPS}:colors=white:draw=full:"
            f"scale=sqrt,scale={w}:{h // 5}[wave];"
            "[back][wave]overlay=0:H*7/8-h/2:shortest=1,format=yuv420p[v]"
        )
    else:
        graph = f"[0:v]{still}[v]"
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-i", str(frame), *audio.SAFE_INPUT, "-i", str(sound),
        "-filter_complex", graph, "-map", "[v]", "-map", "1:a:0", "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-movflags", "+faststart", *audio.disclosure(ai_generated),
        "-progress", "pipe:1", "-nostats", str(dest),
    ]  # fmt: skip
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:  # noqa: S603
        try:
            for line in p.stdout:
                key, _, value = line.decode().strip().partition("=")
                if key == "out_time_us" and value.isdigit():
                    on_progress(min(int(value) / 1_000_000 / max(seconds, 0.001), 1))
        except BaseException:
            p.kill()
            raise
    if p.returncode:
        raise audio.AudioError("The video could not be made from this file. Try another sound or picture.")
