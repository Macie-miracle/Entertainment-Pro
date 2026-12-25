"""Turning a script into pieces an engine can read."""

import re
from collections.abc import Callable
from dataclasses import dataclass

# "[Sokha]: Hello" or "Sokha: Hello" at the start of a line. A bare "[laughs]" is ordinary text.
_SPEAKER = re.compile(r"^\s*(?:\[([^\]\n]{1,40})\]\s*:|([^\W\d_][^:\n\[\]]{0,39}):)\s*(.*)$")
# After sentence punctuation. Khmer (។ ៕), Chinese and Japanese put no space after it.
_SENTENCES = re.compile(r"(?<=[.!?؟।])\s+|(?<=[។៕。！？])\s*|\n+")
_CLAUSES = re.compile(r"(?<=[,;:،])\s+|(?<=[，；、])|(?<=\u200b)|\s+")


@dataclass
class Turn:
    speaker: str | None
    text: str


def speakers_in(text: str) -> list[str]:
    """Names in square brackets, in order of appearance."""
    return list(
        dict.fromkeys(m.group(1).strip() for line in text.splitlines() if (m := _SPEAKER.match(line)) and m.group(1))
    )


def parse_turns(text: str, cast: list[str]) -> list[Turn]:
    """Split a script by speaker, dropping the names so they are never read aloud.

    A name in brackets always counts. Without brackets it must be in the cast, so "Note: ..." stays ordinary text.
    """
    known = {name.casefold(): name for name in cast}
    turns: list[Turn] = []
    for line in text.splitlines():
        m = _SPEAKER.match(line)
        label = (m.group(1) or m.group(2)).strip() if m else ""
        name = known.get(label.casefold()) or (label if m and m.group(1) else None)
        if name:
            turns.append(Turn(name, m.group(3)))
        elif turns:
            turns[-1].text += "\n" + line
        else:
            turns.append(Turn(None, line))
    return [Turn(t.speaker, t.text.strip()) for t in turns if t.text.strip()]


def map_spoken(text: str, cast: list[str], change: Callable[[str], str]) -> str:
    """Change what is said and leave the speakers' names alone, so they still match their voices."""
    known = {name.casefold() for name in cast}
    out = []
    for line in text.split("\n"):
        m = _SPEAKER.match(line)
        named = m and (m.group(1) or m.group(2).strip().casefold() in known)
        out.append(line[: m.start(3)] + change(m.group(3)) if named else change(line))
    return "\n".join(out)


def split_text(text: str, limit: int) -> list[str]:
    """Whole sentences where possible, joined up to `limit` characters; longer ones break at clauses."""
    pieces: list[str] = []
    for sentence in filter(None, (s.strip() for s in _SENTENCES.split(text) if s)):
        if len(sentence) <= limit:
            pieces.append(sentence)
            continue
        current = ""
        for clause in filter(None, _CLAUSES.split(sentence)):
            while len(clause) > limit:  # no break point at all, e.g. unsegmented Khmer
                if current:
                    pieces.append(current)
                    current = ""
                cut = _safe_cut(clause, limit)
                pieces.append(clause[:cut])
                clause = clause[cut:]
            joined = _join(current, clause)
            if len(joined) > limit:
                pieces.append(current)
                current = clause
            else:
                current = joined
        if current:
            pieces.append(current)
    chunks: list[str] = []
    for piece in pieces:
        if chunks and len(joined := _join(chunks[-1], piece)) <= limit:
            chunks[-1] = joined
        else:
            chunks.append(piece)
    return [c for c in chunks if any(ch.isalnum() for ch in c)]


def _join(a: str, b: str) -> str:
    if not a:
        return b
    return a + b if a[-1] in "，；、。！？\u200b" else f"{a} {b}"


def _safe_cut(text: str, limit: int) -> int:
    """A cut that never separates a Khmer consonant from its vowels, signs or subscript."""
    cut = limit
    while cut > limit // 2 and (
        "\u17b4" <= text[cut] <= "\u17d3" or text[cut] == "\u17dd" or text[cut - 1] == "\u17d2"
    ):
        cut -= 1
    return cut


def apply_pronunciations(text: str, rules: list[tuple[str, str]]) -> str:
    """Replace each term with how it should be said. One pass, longest first, so rules don't feed each other."""
    if not rules:
        return text
    table = {term.casefold(): said for term, said in rules}
    # \\b only means something next to Latin-style words; Khmer and Chinese are written without spaces.
    parts = [
        (r"\b" if t[0].isascii() and t[0].isalnum() else "") + re.escape(t)
        + (r"\b" if t[-1].isascii() and t[-1].isalnum() else "")
        for t in sorted((t for t, _ in rules), key=len, reverse=True)
    ]  # fmt: skip
    return re.sub("|".join(parts), lambda m: table.get(m.group(0).casefold(), m.group(0)), text, flags=re.IGNORECASE)
