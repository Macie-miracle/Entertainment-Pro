import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { findSpeech } from "./audio.ts";
import { toSrt, toTxt } from "./subtitles.ts";
import { sentences, spellOut } from "./text.ts";

const readings = JSON.parse(readFileSync(new URL("../../../../backend/tests/khmer_readings.json", import.meta.url), "utf8")) as Record<string, string>;

test("numbers, dates and money read the same as on the server", () => {
  for (const [written, said] of Object.entries(readings)) {
    assert.equal(spellOut(written), said);
    assert.equal(spellOut(said), said);
  }
  for (const same of ["សួស្តី អ្នកទាំងអស់គ្នា។", "SALE ថ្ងៃនេះ", "Honda Dream", "31/02/2026", "ទៅៗមកៗ", "app.example.com"])
    assert.ok(spellOut(same) === same || same.includes("/"), same);
  assert.equal(spellOut("ក\u17c1\u17b6"), "ក\u17c4");
  assert.equal(spellOut("សួស្តី! ការប្រជុំចាប់ផ្តើមនៅម៉ោង ៩ ព្រឹក។"), "សួស្តី! ការប្រជុំចាប់ផ្តើមនៅម៉ោង ប្រាំបួន ព្រឹក។");
});

test("text is cut at sentences and never inside a letter", () => {
  assert.deepEqual(sentences("សួស្តី! ការប្រជុំ។\n\nបាទ"), ["សួស្តី!", "ការប្រជុំ។", "បាទ"]);
  assert.deepEqual(sentences(" ។ !"), []);
  const long = "ស្រ្តី".repeat(200);
  const parts = sentences(long);
  assert.equal(parts.join(""), long);
  for (const p of parts) assert.ok(p.length <= 160 && !/^[\u17b6-\u17d3]/.test(p) && !p.endsWith("\u17d2"));
});

test("speech is found where it is", () => {
  const rate = 16_000;
  const sound = new Float32Array(rate * 20);
  let seed = 1;
  const random = () => ((seed = (seed * 16_807) % 2_147_483_647) / 2_147_483_647) * 2 - 1;
  for (let i = 0; i < sound.length; i++) sound[i] = 0.002 * random();
  for (const [a, b] of [[1, 2.5], [4, 5], [6, 19]] as const) for (let i = a * rate; i < b * rate; i++) sound[i] = 0.3 * Math.sin(i / 8);
  const found = findSpeech(sound);
  assert.ok(Math.abs((found[0]?.start ?? 0) - 1) < 0.2 && Math.abs((found[0]?.end ?? 0) - 2.5) < 0.2);
  assert.ok(Math.abs((found[1]?.start ?? 0) - 4) < 0.2);
  assert.ok(found.length >= 4 && found.every((s, i) => s.end - s.start <= 10.4 && s.end > s.start && s.start >= (found[i - 1]?.end ?? 0) - 1e-9));
  assert.deepEqual(findSpeech(new Float32Array(rate)), []);
});

test("subtitles have real times and skip empty lines", () => {
  const lines = [{ start: 0.5, end: 1.75, text: "សួស្តី\n\nបាទ" }, { start: 2, end: 3, text: " " }, { start: 3661.0004, end: 3662.5, text: "ទេ" }];
  assert.equal(toSrt(lines), "1\n00:00:00,500 --> 00:00:01,750\nសួស្តី បាទ\n\n2\n01:01:01,000 --> 01:01:02,500\nទេ\n");
  assert.equal(toTxt(lines), "សួស្តី បាទ\nទេ\n");
});
