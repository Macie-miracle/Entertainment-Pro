import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const problems: string[] = [];
let page: Page;
let transcript = "";

// One person's session from start to finish. Each step uses what the one before it made.
test.describe.configure({ mode: "serial" });

test.beforeAll(async ({ browser }) => {
  page = await (await browser.newContext()).newPage();
  page.on("pageerror", (e) => problems.push(e.message));
  // Being signed out (401) and asking for a missing Khmer voice (422) are part of the story below.
  page.on("console", (m) => m.type() === "error" && !/status of (401|422)/.test(m.text()) && problems.push(m.text()));
});
test.afterAll(() => page.context().close());

const seconds = (file: string) =>
  Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", file]).toString());

test("signing up opens the app", async () => {
  await page.goto("/speech");
  await expect(page).toHaveURL(/login/);
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill("Sokha Chan");
  await page.getByLabel("Email").fill("sokha@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Sokha" })).toBeVisible();
});

test("a project can be made", async () => {
  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByRole("dialog").getByLabel("Name").fill("Car commercial");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Car commercial" })).toBeVisible();
  await page.getByRole("link", { name: "Generate speech" }).click();
});

test("a two-voice script becomes real audio", async () => {
  await page.getByLabel("Script").fill("[Anna]: Welcome to the studio.\n[Ben]: This car was built for the long road home.");
  await page.getByRole("button", { name: "Choose a voice for Ben" }).click();
  await page.getByRole("button", { name: "Choose: Michael" }).click();
  await expect(page.getByText("Michael")).toBeVisible();
  await page.getByRole("button", { name: "Generate speech" }).click();
  const row = page.getByRole("listitem").filter({ hasText: "Welcome to the studio" }).last();
  await expect(row.getByRole("button", { name: /^Play/ })).toBeVisible({ timeout: 60_000 });

  await row.getByLabel(/^Download/).click();
  const download = page.waitForEvent("download");
  await row.getByRole("link", { name: "WAV" }).click();
  const file = await (await download).path();
  expect(readFileSync(file).subarray(0, 4).toString()).toBe("RIFF");
  expect(seconds(file)).toBeGreaterThan(3);

  await row.getByRole("button", { name: /^Play/ }).click();
  await expect(page.getByRole("region", { name: "Player" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.querySelector("audio")?.currentTime ?? 0)).toBeGreaterThan(0.5);
});

test("the player keeps going on other pages", async () => {
  await page.getByRole("link", { name: "Speech to text" }).click();
  await expect(page.getByRole("region", { name: "Player" })).toBeVisible();
  await page.getByRole("button", { name: "Close player" }).click();
});

test("that audio transcribes back, and edits are kept", async () => {
  await page.getByRole("button", { name: "From library" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Welcome to the studio/ }).click();
  await page.getByRole("button", { name: "Transcribe", exact: true }).click();
  await page.getByRole("link", { name: "Open transcript" }).click({ timeout: 60_000 });
  const texts = page.getByRole("textbox", { name: /^Text at/ });
  const all = async () => (await texts.evaluateAll((e) => e.map((t) => (t as HTMLTextAreaElement).value))).join(" ");
  await expect(texts.first()).toBeVisible();
  expect(await all()).toMatch(/long road home/i);

  await texts.first().fill("ស្វាគមន៍មកកាន់ស្ទូឌីយោ");
  await expect(page.getByText("All changes saved")).toBeVisible();
  await page.reload();
  await expect(texts.first()).toHaveValue("ស្វាគមន៍មកកាន់ស្ទូឌីយោ");

  await page.getByLabel("Export transcript").click();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Subtitles (SRT)" }).click();
  const srt = readFileSync(await (await download).path(), "utf8");
  expect(srt).toMatch(/^1\n00:00:0\d,\d{3} --> 00:00:0\d,\d{3}\nស្វាគមន៍មកកាន់ស្ទូឌីយោ/);
});

test("a microphone recording can be cleaned up", async () => {
  await page.getByRole("link", { name: "Audio clean-up" }).click();
  await page.getByRole("button", { name: "Record" }).click();
  await expect(page.getByRole("timer")).toHaveText("0:03");
  await page.getByRole("button", { name: "Stop and use" }).click();
  await expect(page.getByText(/^Recording .+webm$/)).toBeVisible();
  await page.getByRole("button", { name: "Clean up audio" }).click();
  const table = page.getByRole("region", { name: "Before and after" });
  await expect(table).toBeVisible({ timeout: 60_000 });
  await expect(table.getByRole("row", { name: /Loudness/ })).toContainText("LUFS");
});

test("a sound and a picture become a video that plays", async () => {
  const picture = test.info().outputPath("cover.png");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=teal:s=800x600", "-frames:v", "1", picture]);
  await page.getByRole("link", { name: "Video maker" }).click();
  await page.getByRole("button", { name: "From library" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Welcome to the studio/ }).click();
  await page.getByLabel("Picture file").setInputFiles(picture);
  await expect(page.getByAltText("Your picture")).toBeVisible();
  await page.getByLabel("Shape").selectOption("portrait");
  await page.getByRole("button", { name: /^Make video/ }).click();
  const watch = page.getByRole("main").getByRole("button", { name: /^Watch/ });
  await expect(watch).toBeVisible({ timeout: 60_000 });
  await page.getByRole("main").getByLabel(/^Download/).click();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "MP4 video" }).click();
  const file = await (await download).path();
  const size = execFileSync("ffprobe", ["-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", file]);
  expect(size.toString().trim()).toBe("1080,1920");
  await watch.click();
  await expect.poll(() => page.locator("dialog video").evaluate((v: HTMLVideoElement) => v.currentTime * v.videoWidth)).toBeGreaterThan(300);
  await page.getByRole("button", { name: "Close" }).click();
});

/** Speech from a built-in voice, which stands in for a real person. */
function speak(voice: string, text: string): string {
  const file = test.info().outputPath(`${voice}-${text.length}.wav`);
  const code = `import sys
from pathlib import Path
from app import audio
from app.engines import local
voice = next(v for v in local.voices() if v.name == sys.argv[1])
audio.write_raw_wav(local.synthesize(sys.argv[2], voice, "en", None), 24000, Path(sys.argv[3]))`;
  const backend = path.join(__dirname, "../../backend");
  const env = { ...process.env, VE_MODELS_DIR: process.env.VE_MODELS_DIR ?? path.join(backend, "data/models") };
  execFileSync(process.env.VE_PYTHON ?? path.join(backend, ".venv/bin/python"), ["-c", code, voice, text, file], { cwd: backend, env });
  return file;
}

/** Makes the microphone hear a file, from the moment recording starts. */
async function microphone(file: string) {
  await page.evaluate(async (data) => {
    navigator.mediaDevices.getUserMedia = async () => {
      const context = new AudioContext();
      const source = context.createBufferSource();
      source.buffer = await context.decodeAudioData(Uint8Array.from(atob(data), (c) => c.charCodeAt(0)).buffer);
      const out = context.createMediaStreamDestination();
      source.connect(out);
      source.start(context.currentTime + 0.3);
      return out.stream;
    };
  }, readFileSync(file).toString("base64"));
}

test("a voice is cloned only after its speaker reads the statement", async () => {
  test.setTimeout(240_000);
  await page.getByRole("link", { name: "Voice cloning" }).click();
  await page.getByLabel("Speaker's full name").fill("Bella Kim");
  await page.getByLabel("Name for the voice").fill("Bella copy");
  await page.getByRole("button", { name: "Get the consent statement" }).click();
  const quote = page.locator("blockquote");
  await expect(quote).toContainText("Bella Kim");
  // The statement can be swapped for a Khmer one and back. Each has its own code words.
  const first = await quote.innerText();
  await page.getByRole("button", { name: "Read it in Khmer instead" }).click();
  await expect(quote).toContainText("ខ្ញុំឈ្មោះ Bella Kim");
  await page.getByRole("button", { name: "Read it in English instead" }).click();
  await expect(quote).toContainText("My name is Bella Kim");
  const statement = await quote.innerText();
  expect(statement).not.toBe(first);
  const sample = "The quick brown fox walked slowly along the river while the morning sun was rising. Every day we learn something new about the people around us, and that makes life interesting. Later we sat down and talked.";
  await page.locator("input[type=file]").last().setInputFiles([speak("Bella", sample), speak("Bella", `${sample} And then we went home.`)]);
  await expect(page.getByRole("button", { name: /^Remove Bella/ })).toHaveCount(2);

  const make = page.getByRole("button", { name: /Check consent/ });
  // A muted microphone is noticed while recording, and nothing silent is handed over.
  const quiet = test.info().outputPath("quiet.wav");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "aevalsrc=exprs=0:duration=6", quiet]);
  await microphone(quiet);
  await page.getByRole("button", { name: "Record" }).first().click();
  await expect(page.getByText("No sound is coming from your microphone")).toBeVisible();
  await page.getByRole("button", { name: "Stop and use" }).click();
  await expect(page.getByText("Nothing was recorded")).toBeVisible();

  const wrong = speak("Michael", statement);
  await microphone(wrong);
  await page.getByRole("button", { name: "Record" }).first().click();
  await page.waitForTimeout((seconds(wrong) + 1) * 1000);
  await page.getByRole("button", { name: "Stop and use" }).click();
  await make.click();
  await expect(page.getByText("doesn't sound like the same person")).toBeVisible({ timeout: 60_000 });

  // The statement can also be a video, like one from a phone.
  const video = test.info().outputPath("statement.mov");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "testsrc=s=176x144:r=10", "-i", speak("Bella", statement), "-shortest", video]);
  await page.getByRole("button", { name: "Change file" }).click();
  await expect(page.getByText("doesn't sound like the same person")).toHaveCount(0);
  await page.locator("input[type=file]").first().setInputFiles(video);
  await expect(page.getByText("statement.mov")).toBeVisible();
  // The same video in both steps is noticed.
  await page.locator("input[type=file]").setInputFiles(video);
  await expect(page.getByText("the same file as in step 1")).toBeVisible();
  await page.getByRole("button", { name: "Remove statement.mov" }).click();
  await make.click();
  const row = page.getByRole("listitem").filter({ hasText: "Bella copy" });
  await expect(row).toContainText("Bella Kim agreed", { timeout: 90_000 });

  await row.getByRole("button", { name: "Copy speaker's link" }).click();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  await row.getByRole("link", { name: "Use" }).click();
  await page.getByLabel("Script").fill("This is a copy of my voice.");
  await page.getByRole("button", { name: "Generate speech" }).click();
  const speech = page.getByRole("listitem").filter({ hasText: "This is a copy" });
  await expect(speech.getByRole("button", { name: /^Play/ })).toBeVisible({ timeout: 60_000 });

  // The speaker has no account, and their decision takes effect at once.
  const speaker = await (await page.context().browser()!.newContext()).newPage();
  await speaker.goto(link);
  expect((await new AxeBuilder({ page: speaker }).analyze()).violations).toEqual([]);
  await speaker.getByRole("button", { name: "Withdraw consent" }).click();
  await speaker.getByRole("dialog").getByRole("button", { name: "Withdraw consent" }).click();
  await expect(speaker.getByText("The voice is switched off")).toBeVisible();
  await speaker.context().close();
  await page.getByRole("link", { name: "Voice cloning" }).click();
  await expect(row).toContainText("Switched off");
});

test("a recording can be given an effect", async () => {
  await page.getByRole("link", { name: "Voice changer" }).click();
  await page.getByRole("button", { name: "From library" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Welcome to the studio/ }).click();
  await page.getByLabel("Effect").selectOption("robot");
  await page.getByRole("button", { name: "Change voice" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Welcome to the studio" }).getByRole("button", { name: /^Play/ })).toBeVisible({ timeout: 30_000 });
});

test("a large upload gets through", async () => {
  await page.getByRole("link", { name: "Media", exact: true }).click();
  const file = test.info().outputPath("long.wav");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "sine=d=400:r=48000", "-ac", "2", file]); // 77 MB
  await page.locator("input[type=file]").setInputFiles(file);
  await expect(page.getByText("long.wav")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Delete long.wav" }).click();
  await page.getByRole("button", { name: "Delete file" }).click();
  await expect(page.getByText("long.wav")).toHaveCount(0);
});

test("Khmer explains what it needs", async () => {
  await page.getByRole("link", { name: "Text to speech" }).click();
  await page.getByLabel("Language").selectOption("km");
  await page.getByLabel("Script").fill("សួស្តី");
  await expect(page.getByText("No Khmer voice is available yet")).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate speech" })).toBeDisabled();
  await page.getByRole("link", { name: "Open the Model center" }).click();
  await expect(page.getByRole("row", { name: /Khmer/ })).toContainText("Free on the Languages page");
});

test("an API key works from outside the browser", async ({ playwright }) => {
  await page.getByRole("link", { name: "Developer API" }).click();
  await page.getByLabel("Name for a new key").fill("Test");
  await page.getByRole("button", { name: "Create key" }).click();
  const key = await page.getByLabel("New key", { exact: true }).inputValue();
  const http = await playwright.request.newContext({ baseURL: "http://127.0.0.1:3100", extraHTTPHeaders: { Authorization: `Bearer ${key}` } });
  expect((await http.get("/api/v1/media")).status()).toBe(200);
  expect((await http.get("/api/v1/me")).status()).toBe(401);
  await page.keyboard.press("Escape");
});

test("search jumps to a transcript with the keyboard", async () => {
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: /Search/ }).fill("welcome");
  await expect(page.getByRole("option", { name: /Transcript/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/transcripts/);
  transcript = new URL(page.url()).pathname;
});

for (const theme of ["light", "dark"]) {
  test(`every page is accessible in ${theme} mode`, async () => {
    await page.evaluate((t) => localStorage.setItem("theme", t), theme);
    const failures: string[] = [];
    for (const url of ["/", "/languages", "/speech", "/transcribe", "/changer", "/cloning", "/design", "/listening", "/enhance", "/video", "/projects", "/media", "/voices", "/models", "/usage", "/developer", "/settings", transcript]) {
      await page.goto(url);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
      const { violations } = await new AxeBuilder({ page }).analyze();
      failures.push(...violations.map((v) => `${url} ${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`));
    }
    expect(failures).toEqual([]);
  });
}

test("nothing overflows on a phone", async () => {
  await page.setViewportSize({ width: 360, height: 740 });
  const wide: string[] = [];
  for (const url of ["/", "/languages", "/speech", "/transcribe", "/changer", "/cloning", "/design", "/listening", "/enhance", "/video", "/media", "/voices", "/models", "/usage", "/developer", "/settings", transcript]) {
    await page.goto(url);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) wide.push(url);
  }
  expect(wide).toEqual([]);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Home" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Sokha" })).toBeVisible();
});

test("the browser console stayed clean", () => {
  expect(problems).toEqual([]);
});
