import csv
import io
import json
import re

from docx import Document

from ..models import Transcript

MIME = {
    "txt": "text/plain; charset=utf-8",
    "srt": "application/x-subrip; charset=utf-8",
    "vtt": "text/vtt; charset=utf-8",
    "json": "application/json",
    "csv": "text/csv; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def clock(seconds: float, sep: str) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3_600_000:02}:{ms // 60_000 % 60:02}:{ms // 1000 % 60:02}{sep}{ms % 1000:03}"


def _line(s: dict) -> str:
    # A blank line would end the subtitle early.
    text = re.sub(r"\s*\n\s*", " ", s["text"]).strip()
    return f"{s['speaker']}: {text}" if s.get("speaker") else text


def _cell(value: str) -> str:
    """Spreadsheets run cells that start with these characters as formulas."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def export(t: Transcript, fmt: str) -> bytes:
    segments = t.segments
    if fmt == "txt":
        return "\n".join(_line(s) for s in segments).encode()
    if fmt == "srt":
        return "\n".join(
            f"{i}\n{clock(s['start'], ',')} --> {clock(s['end'], ',')}\n{_line(s)}\n" for i, s in enumerate(segments, 1)
        ).encode()
    if fmt == "vtt":
        cues = "\n".join(
            f"{clock(s['start'], '.')} --> {clock(s['end'], '.')}\n"
            f"{_line(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}\n"
            for s in segments
        )
        return f"WEBVTT\n\n{cues}".encode()
    if fmt == "json":
        return json.dumps(
            {"title": t.title, "language": t.language, "duration_seconds": t.duration_seconds, "segments": segments},
            ensure_ascii=False, indent=2,
        ).encode()  # fmt: skip
    if fmt == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["start", "end", "speaker", "text"])
        for s in segments:
            w.writerow([s["start"], s["end"], _cell(s.get("speaker") or ""), _cell(s["text"])])
        return out.getvalue().encode("utf-8-sig")  # Excel needs the mark to read Khmer correctly
    doc = Document()
    doc.add_heading(t.title, 1)
    for s in segments:
        p = doc.add_paragraph()
        p.add_run(f"{clock(s['start'], '.')[:8]}  ").italic = True
        p.add_run(_line(s))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
