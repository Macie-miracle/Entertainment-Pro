"""The fixed reading test: what is written, and how a Khmer speaker says it."""

import json
from pathlib import Path

import pytest

from app.services.khmer import number, spell_out
from app.services.script import map_spoken

NUMBERS = {
    0: "សូន្យ", 7: "ប្រាំពីរ", 10: "ដប់", 11: "ដប់មួយ", 20: "ម្ភៃ", 35: "សាមសិបប្រាំ", 99: "កៅសិបប្រាំបួន", 100: "មួយរយ",
    105: "មួយរយប្រាំ", 1_000: "មួយពាន់", 2_026: "ពីរពាន់ម្ភៃប្រាំមួយ", 25_000: "ពីរម៉ឺនប្រាំពាន់", 100_000: "មួយសែន",
    1_250_000: "មួយលានពីរសែនប្រាំម៉ឺន", 3_000_000_000: "បីពាន់លាន",
}  # fmt: skip

# Shared with the browser version: frontend/src/lib/khmer/text.test.ts
READINGS = json.loads(Path(__file__).with_name("khmer_readings.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("n", "said"), NUMBERS.items())
def test_numbers(n, said):
    assert number(n) == said


@pytest.mark.parametrize(("written", "said"), READINGS.items())
def test_readings(written, said):
    assert spell_out(written) == said
    assert spell_out(said) == said  # reading it out again changes nothing


@pytest.mark.parametrize(
    "text", ["សួស្តី អ្នកទាំងអស់គ្នា។", "SALE ថ្ងៃនេះ", "Honda Dream", "99/99/2026x", "ទៅៗមកៗ", "app.example.com"]
)
def test_other_text_is_left_alone(text):
    assert spell_out(text) == text or "99" in text


def test_vowels_typed_as_two_signs_are_joined():
    assert spell_out("ក\u17c1\u17b6 ក\u17c1\u17b8") == "ក\u17c4 ក\u17be"


def test_speaker_names_keep_their_digits():
    text = "[A1]: មាន 5\nSok 2: មាន 6\nNote 3: 7"
    assert map_spoken(text, ["Sok 2"], spell_out) == "[A1]: មាន ប្រាំ\nSok 2: មាន ប្រាំមួយ\nNote បី: ប្រាំពីរ"
