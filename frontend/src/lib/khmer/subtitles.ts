export type Line = { start: number; end: number; text: string };

function stamp(seconds: number): string {
  const ms = Math.max(0, Math.round(seconds * 1000));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(Math.floor(ms / 3_600_000))}:${two(Math.floor(ms / 60_000) % 60)}:${two(Math.floor(ms / 1000) % 60)},${String(ms % 1000).padStart(3, "0")}`;
}

const oneLine = (s: string) => s.replace(/\s*\n\s*/g, " ").trim(); // a blank line would end the subtitle early
const filled = (lines: Line[]) => lines.filter((l) => l.text.trim());

export const toTxt = (lines: Line[]) => `${filled(lines).map((l) => oneLine(l.text)).join("\n")}\n`;
export const toSrt = (lines: Line[]) => filled(lines).map((l, i) => `${i + 1}\n${stamp(l.start)} --> ${stamp(l.end)}\n${oneLine(l.text)}\n`).join("\n");
