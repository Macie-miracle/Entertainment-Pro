"""Writes out numbers, dates, money and abbreviations in Khmer words, so a voice has nothing to guess.

Speech engines differ in how they read "25/12/2026" or "10.000៛" inside a Khmer sentence. Spelling everything out
first makes the reading the same with each of them, and lets the user see it before paying.
"""

import re
import unicodedata
from datetime import date

_UNITS = ["សូន្យ", "មួយ", "ពីរ", "បី", "បួន", "ប្រាំ", "ប្រាំមួយ", "ប្រាំពីរ", "ប្រាំបី", "ប្រាំបួន"]
_TENS = ["", "ដប់", "ម្ភៃ", "សាមសិប", "សែសិប", "ហាសិប", "ហុកសិប", "ចិតសិប", "ប៉ែតសិប", "កៅសិប"]
_POWERS = [(1_000_000, "លាន"), (100_000, "សែន"), (10_000, "ម៉ឺន"), (1_000, "ពាន់"), (100, "រយ")]
_MONTHS = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"]
_LETTERS = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    ["អេ", "ប៊ី", "ស៊ី", "ឌី", "អ៊ី", "អេហ្វ", "ជី", "អេច", "អាយ", "ជេ", "ខេ", "អិល", "អឹម", "អិន", "អូ", "ភី", "ឃ្យូ", "អារ",
     "អេស", "ធី", "យូ", "វី", "ដាប់ប៊លយូ", "អ៊ិច", "វ៉ាយ", "ហ្សេត"], strict=True,
))  # fmt: skip
# Capitals that are said letter by letter although they contain a vowel. Without one, capitals are always spelled.
_SPELLED = {
    "ABA",
    "AI",
    "API",
    "ATM",
    "CEO",
    "EU",
    "GPS",
    "HR",
    "ID",
    "IT",
    "QR",
    "SUV",
    "UK",
    "UN",
    "USA",
    "USB",
    "US",
    "VIP",
}
_WORDS = {"ASEAN": "អាស៊ាន", "COVID": "កូវីដ", "OK": "អូខេ"}
_MEASURES = {
    "km/h": "គីឡូម៉ែត្រក្នុងមួយម៉ោង", "km": "គីឡូម៉ែត្រ", "cm": "សង់ទីម៉ែត្រ", "mm": "មីលីម៉ែត្រ", "m": "ម៉ែត្រ",
    "kg": "គីឡូក្រាម", "g": "ក្រាម", "ml": "មីលីលីត្រ", "l": "លីត្រ", "GB": "ជីហ្គាបៃ", "MB": "មេហ្គាបៃ", "kW": "គីឡូវ៉ាត់",
    "cc": "សេសេ", "°C": "អង្សាសេ", "%": "ភាគរយ",
}  # fmt: skip
_DIGITS = str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789")

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3}){2,}|\d+(?:\.\d+)?"
_FREE = r"(?<![A-Za-z\d.,/])"  # not inside a longer number or a name like "MP3"
_END = r"(?![A-Za-z\d]|[.,/]\d)"
_RIEL = r"\s*(?:៛|KHR\b|រៀល)"
_USD = r"\s*(?:USD\b|ដុល្លារ)"


def number(n: int) -> str:
    if n < 10:
        return _UNITS[n]
    if n < 100:
        return _TENS[n // 10] + (_UNITS[n % 10] if n % 10 else "")
    size, name = next(p for p in _POWERS if n >= p[0])
    return number(n // size) + name + (number(n % size) if n % size else "")


def digits(s: str) -> str:
    return " ".join(_UNITS[int(c)] for c in s if c.isdigit())


def _amount(s: str) -> str:
    """A written number, with or without separators and decimals."""
    s = s.replace(",", "")
    if s.count(".") > 1:
        s = s.replace(".", "")
    whole, _, rest = s.partition(".")
    if len(whole) > 12 or (len(whole) > 1 and whole[0] == "0"):
        return digits(whole)
    return number(int(whole)) + (f"ចុច{digits(rest)}" if rest else "")


def _riel(m: re.Match) -> str:
    s = m["n"]
    # 10.000៛ is ten thousand: nobody writes a fraction of a riel.
    if re.fullmatch(r"\d{1,3}\.\d{3}", s):
        s = s.replace(".", "")
    return _amount(s) + "រៀល"


def _dollars(m: re.Match) -> str:
    written = m["n"] or m["x"]
    whole, _, cents = written.replace(",", "").partition(".")
    if cents and len(cents) > 2:
        return _amount(written) + "ដុល្លារ"
    c = int(cents.ljust(2, "0")) if cents else 0
    if not int(whole) and c:
        return number(c) + "សេន"
    return number(int(whole)) + "ដុល្លារ" + (number(c) + "សេន" if c else "")


def _date(m: re.Match) -> str:
    g = m.groupdict()
    d, mo, y = (int(g[k] or g[k + "2"]) for k in "dmy")
    try:
        date(y, mo, d)
    except ValueError:
        return m[0]
    return f"ថ្ងៃទី{number(d)} ខែ{_MONTHS[mo - 1]} ឆ្នាំ{number(y)}"


def _time(m: re.Match) -> str:
    h, minute, half = int(m["h"]), int(m["min"]), (m["half"] or "").upper().replace(".", "")
    if h > 23 or minute > 59 or (half and not 1 <= h <= 12):
        return m[0]
    part = ""
    if half == "AM":
        part = "យប់" if h == 12 or h < 4 else "ព្រឹក"
    elif half == "PM":
        part = "ថ្ងៃត្រង់" if h == 12 else "រសៀល" if h < 5 else "ល្ងាច" if h < 7 else "យប់"
    return "ម៉ោង" + number(h) + (number(minute) + "នាទី" if minute else "") + part


def _phone(m: re.Match) -> str:
    groups = [digits(g) for g in re.findall(r"\d+", m[0])]
    return ("បូក " if m[0].startswith("+") else "") + " ".join(groups)


def _range(m: re.Match) -> str:
    a, b = m["a"], m["b"]
    return f"{a}ដល់{b}" if float(a.replace(",", "")) < float(b.replace(",", "")) else m[0]


def _capitals(m: re.Match) -> str:
    word, tail = m[1], m[2]
    if word in _WORDS:
        said = _WORDS[word]
    elif word in _SPELLED or not set(word) & set("AEIOUY") or (tail and len(word) == 1):
        said = " ".join(_LETTERS[c] for c in word)
    else:
        return m[0]
    return f"{said} {number(int(tail))}" if tail else said


_RULES: list[tuple[re.Pattern, object]] = [(re.compile(p), f) for p, f in [
    (r"(?:ថ្ងៃទី\s*)?(?<![\d/.-])(?:(?P<d>\d{1,2})(?P<s>[/.-])(?P<m>\d{1,2})(?P=s)(?P<y>\d{4})"
     r"|(?P<y2>\d{4})-(?P<m2>\d{1,2})-(?P<d2>\d{1,2}))(?![\d/-])", _date),
    (r"(?:ម៉ោង\s*)?(?<![\d:])(?P<h>\d{1,2}):(?P<min>\d{2})(?![\d:])(?:\s*(?P<half>(?:[AaPp]\.[Mm]\.|[AaPp][Mm]\b)))?", _time),
    (r"(?<![\w+.,/-])(?:\+855[\s-]?\d{2}|0\d{2})(?:[\s-]?\d{3}){2}\d?(?![\w/-]|[.,]\d)", _phone),
    (r"(?<=នាទី)\s?[-–]\s?(?=ម៉ោង)|(?<=[\u1780-\u17d3])[-–](?=ម៉ោង)", lambda m: "ដល់"),
    (rf"{_FREE}(?P<a>{_NUM})\s?[-–]\s?(?P<b>{_NUM})(?=\D|$)(?![-–/]\d)", _range),
    (rf"\$\s?(?P<n>{_NUM})(?!\d)|{_FREE}(?P<x>{_NUM})(?:\s?\$|{_USD})", _dollars),
    (rf"{_FREE}(?P<n>{_NUM}){_RIEL}", _riel),
    (r"(?:(?<=\s)|^)[-−](?=\d)", lambda m: "ដក"),
    (rf"{_FREE}(?P<n>{_NUM})\s?(?P<u>km/h|km|cm|mm|ml|kg|kW|GB|MB|cc|°C|%|[mgl](?![\w/]))(?![A-Za-z])",
     lambda m: _amount(m["n"]) + _MEASURES[m["u"]]),
    (r"(?<![A-Za-z\d])([A-Z]{1,5})-?(\d{1,4})?(?![A-Za-z\d])", _capitals),
    (rf"{_FREE}(?P<n>{_NUM}){_END}", lambda m: _amount(m["n"])),
]]  # fmt: skip


def clean(text: str) -> str:
    """The same letters in one consistent form: some keyboards store ោ and ើ as two signs."""
    return unicodedata.normalize("NFC", text).replace("\u17c1\u17b6", "\u17c4").replace("\u17c1\u17b8", "\u17be")


def spell_out(text: str) -> str:
    text = clean(text).translate(_DIGITS)
    for pattern, say in _RULES:
        text = pattern.sub(say, text)
    return text
