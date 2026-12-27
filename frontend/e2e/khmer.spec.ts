import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { type BrowserContext, expect, type Page, test } from "@playwright/test";

// The Languages page with the real Khmer models, downloaded from Hugging Face by the page itself (about 400 MB).
const GREETING = "សួស្តី! ការប្រជុំចាប់ផ្តើមនៅម៉ោង ៩ ព្រឹក។";
// Every service that could ever send a bill. Nothing in this file may reach one of them.
const BILLABLE = /microsoft\.com|azure\.com|googleapis\.com|elevenlabs\.io|kiritts\.com/;

test.describe.configure({ mode: "serial" });
let context: BrowserContext;
let page: Page;
const outside: string[] = [];
const problems: string[] = [];

test.beforeAll(async ({ browser }) => {
  // No microphone permission: everything but Record has to work without it.
  context = await browser.newContext({ permissions: ["clipboard-read"], acceptDownloads: true });
  context.on("request", (r) => {
    if (!r.url().startsWith("http://127.0.0.1") && r.url().startsWith("http")) outside.push(r.url());
  });
  page = await context.newPage();
  page.on("pageerror", (e) => problems.push(e.message));
  await page.goto("/login");
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill("Bopha Kim");
  await page.getByLabel("Email").fill("bopha@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("link", { name: "Languages", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Languages", level: 1 })).toBeVisible();
});
test.afterAll(() => context.close());

const probe = (file: string, entry: string) => execFileSync("ffprobe", ["-v", "error", "-show_entries", entry, "-of", "csv=p=0", file]).toString().trim();
const loudness = (file: string) => Number(/mean_volume: (-?[\d.]+)/.exec(execFileSync("sh", ["-c", `ffmpeg -i "$1" -af volumedetect -f null - 2>&1`, "sh", file]).toString())?.[1]);
const ready = (f: "tts" | "stt") => page.getByTestId(`ready-${f}`);

let files = 0;
async function saved(button: string, scope = page.locator("main")) {
  const download = page.waitForEvent("download");
  await scope.getByRole("button", { name: button }).click();
  const d = await download;
  const file = test.info().outputPath(`${++files} ${d.suggestedFilename()}`);
  await d.saveAs(file);
  return file;
}

test("sound can be imported, trimmed and mixed without any model or microphone", async () => {
  const file = test.info().outputPath("tone.wav");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=6", "-af", "volume=-12dB", file]);
  await page.getByRole("tab", { name: "Edit sound" }).click();
  const panel = page.getByRole("tabpanel", { name: "Edit sound" });
  await panel.locator("input[type=file]").setInputFiles(file);
  await expect(panel.getByText("tone")).toBeVisible();
  await panel.getByRole("slider", { name: "Start" }).fill("1");
  await panel.getByRole("slider", { name: "End" }).fill("4");
  const plain = await saved("Download WAV", panel);
  expect(Number(probe(plain, "format=duration"))).toBeCloseTo(3, 1);
  await panel.getByRole("slider", { name: "Volume", exact: true }).fill("0.5");
  const quiet = await saved("Download WAV", panel);
  expect(loudness(plain) - loudness(quiet)).toBeCloseTo(6, 0);

  await panel.getByRole("slider", { name: "Volume", exact: true }).fill("0");
  for (const label of ["សំឡេងភ្លៀង", "សំឡេងកណ្ដឹង", "សំឡេងផ្គរលាន់", "សំឡេងខ្យល់", "សំឡេងរលកសមុទ្រ", "សំឡេងទះដៃ"]) {
    await panel.getByRole("button", { name: new RegExp(label) }).click();
    const mixed = await saved("Download WAV", panel);
    expect(loudness(mixed)).toBeGreaterThan(-50);
    await panel.getByRole("button", { name: /^Remove/ }).click();
  }
  await panel.getByRole("button", { name: /សំឡេងភ្លៀង/ }).click();
  await panel.getByRole("button", { name: "Listen" }).click();
  await expect.poll(() => panel.getByLabel("Edited sound").evaluate((a: HTMLAudioElement) => a.currentTime)).toBeGreaterThan(0.3);
  expect(outside).toEqual([]);
});

test("ten minutes of sound can be made without a recording and kept in Media", async () => {
  await page.getByRole("tab", { name: "Edit sound" }).click();
  const panel = page.getByRole("tabpanel", { name: "Edit sound" });
  await panel.getByRole("button", { name: "Start empty" }).click();
  await panel.getByRole("button", { name: /rain/ }).click();
  const file = await saved("Download WAV", panel);
  expect(Number(probe(file, "format=duration"))).toBeCloseTo(600, 0);
  const end = test.info().outputPath("end.wav");
  execFileSync("ffmpeg", ["-v", "error", "-ss", "595", "-i", file, end]);
  expect(loudness(end)).toBeGreaterThan(-50);
  await panel.getByRole("button", { name: "Save to Media" }).click();
  await expect(page.getByText("Saved to Media.")).toBeVisible();
  const media = await page.evaluate(async () => (await fetch("/api/v1/media")).json());
  expect(media.items[0]).toMatchObject({ name: "Sound, 10 min edited.wav", ai_generated: false });
});

test("a denied microphone is explained and stops nothing", async () => {
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("denied", "NotAllowedError"));
  });
  await page.getByRole("tab", { name: "Transcribe" }).click();
  const panel = page.getByRole("tabpanel", { name: "Transcribe" });
  await panel.getByRole("button", { name: "Record" }).click();
  await expect(page.getByText("The microphone isn't available")).toBeVisible();
  await expect(panel.getByText("Sound, 10 min")).toBeVisible(); // what was imported is still there
});

test("the page is accessible and fits a phone", async () => {
  for (const tab of ["Read aloud", "Transcribe", "Edit sound"]) {
    await page.getByRole("tab", { name: tab }).click();
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.setViewportSize({ width: 360, height: 740 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.setViewportSize({ width: 1280, height: 720 });
  }
});

test("the free cloud is off until someone sets it up, and says so", async () => {
  await page.getByRole("radio", { name: /Free cloud/ }).check();
  await expect(page.getByText("No free cloud service is available right now")).toBeVisible();
  await expect(page.getByText("Paid API plan required")).toBeVisible();
  await expect(page.getByText("Ready in cloud")).toHaveCount(0);
  await page.getByRole("radio", { name: /On this device/ }).check();
});

test("an interrupted download can be tried again, and Khmer text becomes a WAV", async () => {
  await page.getByRole("tab", { name: "Read aloud" }).click();
  await page.getByLabel("Khmer text").fill(GREETING);
  await context.route(/huggingface\.co.*khmer_tts_v3/, (r) => r.abort("connectionreset"), { times: 1 });
  await page.getByRole("button", { name: "Read aloud", exact: true }).click();
  await expect(ready("tts").getByText("The download was interrupted")).toBeVisible();
  await expect(page.getByLabel("Khmer text")).toHaveValue(GREETING);
  await ready("tts").getByRole("button", { name: "Try again" }).click();
  await expect(ready("tts").getByText("Ready offline")).toBeVisible({ timeout: 90_000 });
  await speakGreeting("On this device");
});

async function speakGreeting(engine: string) {
  await page.getByRole("tab", { name: "Read aloud" }).click();
  await page.getByRole("button", { name: "Read aloud", exact: true }).click();
  const result = page.getByRole("region", { name: "Khmer speech" });
  await expect(page.getByRole("button", { name: "Read aloud", exact: true })).toBeEnabled({ timeout: 60_000 });
  await expect(result.getByTestId("made-by")).toContainText(engine);
  const file = await saved("Download WAV", result);
  expect(readFileSync(file).subarray(0, 4).toString()).toBe("RIFF");
  expect(Number(probe(file, "format=duration"))).toBeGreaterThan(2);
  expect(loudness(file)).toBeGreaterThan(-40);
  await result.locator("audio").evaluate((a: HTMLAudioElement) => a.play());
  await expect.poll(() => result.locator("audio").evaluate((a: HTMLAudioElement) => a.currentTime)).toBeGreaterThan(0.3);
  return file;
}

// A native speaker reading a sentence from FLEURS (Google, CC BY 4.0). See e2e/khmer/README.md.
const RECORDING = path.join(__dirname, "khmer/recording.ogg");
const SPOKEN = readFileSync(path.join(__dirname, "khmer/recording.txt"), "utf8").trim();

/** The share of letters that are wrong. */
function errors(heard: string, said: string) {
  const [a, b] = [heard, said].map((s) => [...s.replace(/[^\u1780-\u17d3a-z0-9]/gi, "")]) as [string[], string[]];
  let row = b.map((_, i) => i + 1);
  a.forEach((x, i) => {
    let before = i;
    let left = i + 1;
    row = row.map((up, j) => {
      const best = Math.min(up + 1, left + 1, (j ? before : i) + (x === b[j] ? 0 : 1));
      before = up;
      left = best;
      return best;
    });
  });
  return (row.at(-1) as number) / b.length;
}

async function transcribeRecording(engine: string) {
  await page.getByRole("tab", { name: "Transcribe" }).click();
  const panel = page.getByRole("tabpanel", { name: "Transcribe" });
  await panel.locator("input[type=file]").setInputFiles(RECORDING);
  await panel.getByRole("button", { name: "Transcribe Khmer" }).click();
  await expect(panel.getByTestId("made-by")).toContainText(engine, { timeout: 110_000 });
  const srt = readFileSync(await saved("Subtitles (SRT)", panel), "utf8");
  const txt = readFileSync(await saved("Text (TXT)", panel), "utf8");
  expect(errors(txt, SPOKEN)).toBeLessThan(0.4);
  const seconds = (s: string) => s.split(/[:,]/).reduce((n, x, i) => n + Number(x) * ([3600, 60, 1, 0.001][i] as number), 0);
  const times = [...srt.matchAll(/^(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})$/gm)].map((m) => [seconds(m[1] as string), seconds(m[2] as string)] as const);
  expect(times.length).toBeGreaterThan(0);
  const length = Number(probe(RECORDING, "format=duration"));
  times.forEach(([start, end], i) => {
    expect(end).toBeGreaterThan(start);
    expect(start).toBeGreaterThanOrEqual(times[i - 1]?.[1] ?? 0);
    expect(end).toBeLessThanOrEqual(length + 0.05);
  });
  return { srt, txt, panel };
}

test("a real Khmer recording becomes text and subtitles", async () => {
  const { panel } = await transcribeRecording("On this device");
  const first = panel.getByRole("textbox", { name: /^Text at/ }).first();
  await first.fill("អត្ថបទដែលបានកែ");
  expect(readFileSync(await saved("Subtitles (SRT)", panel), "utf8")).toMatch(/^1\n[\d:,]+ --> [\d:,]+\nអត្ថបទដែលបានកែ\n/);
  await expect(ready("stt").getByText("Ready offline")).toBeVisible();
});

test("a used-up cloud quota ends with a result from this device", async () => {
  const cloud = { id: "azure", name: "Microsoft Azure Speech", company: "Microsoft", tts: true, stt: true, terms: "Free F0 resource.", noncommercial: false, attribution: "", ready: true, reason: null, voices: [{ id: "km-KH-SreymomNeural", name: "Sreymom", gender: "female" }] };
  const asked: string[] = [];
  await page.route("**/api/v1/khmer/cloud", (r) => r.fulfill({ json: [cloud] }));
  await page.route(/\/api\/v1\/khmer\/(speak|transcribe)/, (r) => {
    asked.push(new URL(r.request().url()).pathname);
    return r.fulfill({ status: 503, json: { detail: "The free quota of Microsoft Azure Speech is used up." } });
  });
  await page.reload();
  await expect(page.getByLabel("Khmer text")).toHaveValue(GREETING);
  await page.getByRole("radio", { name: /Free cloud/ }).check();
  await expect(page.getByText("Microsoft will receive your text and your recording.")).toBeVisible();
  await expect(ready("tts").getByText("Ready in cloud")).toBeVisible();
  await speakGreeting("On this device");
  await expect(page.getByRole("region", { name: "Khmer speech" })).toContainText("used up. Done on this device instead");
  await transcribeRecording("On this device");
  expect(asked).toEqual(["/api/v1/khmer/speak", "/api/v1/khmer/transcribe"]); // each asked once, never again
  await page.unrouteAll();
});

test("both work with the internet off, also after opening the page again", async () => {
  const before = outside.length;
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Languages", level: 1 })).toBeVisible();
  await expect(ready("tts").getByText("Ready offline")).toBeVisible();
  await expect(ready("stt").getByText("Ready offline")).toBeVisible();
  await expect(page.getByLabel("Khmer text")).toHaveValue(GREETING);
  await speakGreeting("On this device");
  await transcribeRecording("On this device");
  await context.setOffline(false);
  expect(outside.slice(before)).toEqual([]);
});

test("nothing was ever sent to a service that bills", () => {
  expect(outside.filter((u) => BILLABLE.test(u))).toEqual([]);
  expect(problems).toEqual([]);
});
