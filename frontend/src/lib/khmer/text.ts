/**
 * Prepares Khmer text for the voice on this device: writes out numbers, dates, money and abbreviations in Khmer words,
 * then cuts it into sentences. The same rules as backend/app/services/khmer.py, which the shared readings check.
 */

const UNITS = ["សូន្យ", "មួយ", "ពីរ", "បី", "បួន", "ប្រាំ", "ប្រាំមួយ", "ប្រាំពីរ", "ប្រាំបី", "ប្រាំបួន"];
const TENS = ["", "ដប់", "ម្ភៃ", "សាមសិប", "សែសិប", "ហាសិប", "ហុកសិប", "ចិតសិប", "ប៉ែតសិប", "កៅសិប"];
const POWERS: [number, string][] = [
  [1_000_000, "លាន"],
  [100_000, "សែន"],
  [10_000, "ម៉ឺន"],
  [1_000, "ពាន់"],
  [100, "រយ"],
];
const MONTHS = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"];
const LETTERS = ["អេ", "ប៊ី", "ស៊ី", "ឌី", "អ៊ី", "អេហ្វ", "ជី", "អេច", "អាយ", "ជេ", "ខេ", "អិល", "អឹម", "អិន", "អូ", "ភី", "ឃ្យូ", "អារ", "អេស", "ធី", "យូ", "វី", "ដាប់ប៊លយូ", "អ៊ិច", "វ៉ាយ", "ហ្សេត"];
/** Capitals that are said letter by letter although they contain a vowel. */
const SPELLED = new Set(["ABA", "AI", "API", "ATM", "CEO", "EU", "GPS", "HR", "ID", "IT", "QR", "SUV", "UK", "UN", "USA", "USB", "US", "VIP"]);
const WORDS: Record<string, string> = { ASEAN: "អាស៊ាន", COVID: "កូវីដ", OK: "អូខេ" };
const MEASURES: Record<string, string> = {
  "km/h": "គីឡូម៉ែត្រក្នុងមួយម៉ោង", km: "គីឡូម៉ែត្រ", cm: "សង់ទីម៉ែត្រ", mm: "មីលីម៉ែត្រ", m: "ម៉ែត្រ", kg: "គីឡូក្រាម", g: "ក្រាម", ml: "មីលីលីត្រ",
  l: "លីត្រ", GB: "ជីហ្គាបៃ", MB: "មេហ្គាបៃ", kW: "គីឡូវ៉ាត់", cc: "សេសេ", "°C": "អង្សាសេ", "%": "ភាគរយ",
};

const NUM = String.raw`\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3}){2,}|\d+(?:\.\d+)?`;
const FREE = String.raw`(?<![A-Za-z\d.,/])`; // not inside a longer number or a name like "MP3"
const END = String.raw`(?![A-Za-z\d]|[.,/]\d)`;
const LETTER = String.raw`\p{L}\p{N}_`;
const EDGE = `(?![${LETTER}])`;

export function number(n: number): string {
  if (n < 10) return UNITS[n] as string;
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? (UNITS[n % 10] as string) : "");
  const [size, name] = POWERS.find(([p]) => n >= p) as [number, string];
  return number(Math.floor(n / size)) + name + (n % size ? number(n % size) : "");
}

const digits = (s: string) => [...s.replace(/\D/g, "")].map((c) => UNITS[Number(c)]).join(" ");

/** A written number, with or without separators and decimals. */
function amount(written: string): string {
  let s = written.replaceAll(",", "");
  if (s.split(".").length > 2) s = s.replaceAll(".", "");
  const [whole = "", rest = ""] = s.split(".");
  if (whole.length > 12 || (whole.length > 1 && whole[0] === "0")) return digits(whole);
  return number(Number(whole)) + (rest ? `ចុច${digits(rest)}` : "");
}

type Groups = Record<string, string | undefined>;

function dollars(all: string, g: Groups): string {
  const written = g.n ?? g.x ?? all;
  const [whole = "", cents = ""] = written.replaceAll(",", "").split(".");
  if (cents.length > 2) return `${amount(written)}ដុល្លារ`;
  const c = Number(cents.padEnd(2, "0"));
  if (!Number(whole) && c) return `${number(c)}សេន`;
  return `${number(Number(whole))}ដុល្លារ${c ? `${number(c)}សេន` : ""}`;
}

function day(all: string, g: Groups): string {
  const [d, m, y] = [Number(g.d ?? g.d2), Number(g.m ?? g.m2), Number(g.y ?? g.y2)] as [number, number, number];
  const real = m >= 1 && m <= 12 && y >= 1 && d >= 1 && d <= new Date(Date.UTC(2000 + (y % 400), m, 0)).getUTCDate();
  return real ? `ថ្ងៃទី${number(d)} ខែ${MONTHS[m - 1]} ឆ្នាំ${number(y)}` : all;
}

function time(all: string, g: Groups): string {
  const h = Number(g.h);
  const min = Number(g.min);
  const half = (g.half ?? "").toUpperCase().replaceAll(".", "");
  if (h > 23 || min > 59 || (half && (h < 1 || h > 12))) return all;
  let part = "";
  if (half === "AM") part = h === 12 || h < 4 ? "យប់" : "ព្រឹក";
  if (half === "PM") part = h === 12 ? "ថ្ងៃត្រង់" : h < 5 ? "រសៀល" : h < 7 ? "ល្ងាច" : "យប់";
  return `ម៉ោង${number(h)}${min ? `${number(min)}នាទី` : ""}${part}`;
}

function capitals(all: string, g: Groups): string {
  const word = g.word as string;
  let said = WORDS[word];
  if (!said) {
    if (!SPELLED.has(word) && /[AEIOUY]/.test(word) && !(g.tail && word.length === 1)) return all;
    said = [...word].map((c) => LETTERS[c.charCodeAt(0) - 65]).join(" ");
  }
  return g.tail ? `${said} ${number(Number(g.tail))}` : said;
}

const RULES: [RegExp, (all: string, g: Groups) => string][] = (
  [
    [String.raw`(?:ថ្ងៃទី\s*)?(?<![\d/.\-])(?:(?<d>\d{1,2})(?<s>[/.\-])(?<m>\d{1,2})\k<s>(?<y>\d{4})|(?<y2>\d{4})-(?<m2>\d{1,2})-(?<d2>\d{1,2}))(?![\d/\-])`, day],
    [String.raw`(?:ម៉ោង\s*)?(?<![\d:])(?<h>\d{1,2}):(?<min>\d{2})(?![\d:])(?:\s*(?<half>(?:[AaPp]\.[Mm]\.|[AaPp][Mm]${EDGE})))?`, time],
    [
      String.raw`(?<![${LETTER}+.,/\-])(?:\+855[\s\-]?\d{2}|0\d{2})(?:[\s\-]?\d{3}){2}\d?(?![${LETTER}/\-]|[.,]\d)`,
      (all) => (all.startsWith("+") ? "បូក " : "") + (all.match(/\d+/g) ?? []).map(digits).join(" "),
    ],
    [String.raw`(?<=នាទី)\s?[\-–]\s?(?=ម៉ោង)|(?<=[\u1780-\u17d3])[\-–](?=ម៉ោង)`, () => "ដល់"],
    [
      String.raw`${FREE}(?<a>${NUM})\s?[\-–]\s?(?<b>${NUM})(?=\D|$)(?![\-–/]\d)`,
      (all, g) => (Number(g.a?.replaceAll(",", "")) < Number(g.b?.replaceAll(",", "")) ? `${g.a}ដល់${g.b}` : all),
    ],
    [String.raw`\$\s?(?<n>${NUM})(?!\d)|${FREE}(?<x>${NUM})(?:\s?\$|\s*(?:USD${EDGE}|ដុល្លារ))`, dollars],
    // 10.000៛ is ten thousand: nobody writes a fraction of a riel.
    [
      String.raw`${FREE}(?<n>${NUM})\s*(?:៛|KHR${EDGE}|រៀល)`,
      (_, g) => `${amount(/^\d{1,3}\.\d{3}$/.test(g.n as string) ? (g.n as string).replace(".", "") : (g.n as string))}រៀល`,
    ],
    [String.raw`(?:(?<=\s)|^)[\-−](?=\d)`, () => "ដក"],
    [
      String.raw`${FREE}(?<n>${NUM})\s?(?<u>km/h|km|cm|mm|ml|kg|kW|GB|MB|cc|°C|%|[mgl](?![${LETTER}/]))(?![A-Za-z])`,
      (_, g) => amount(g.n as string) + MEASURES[g.u as string],
    ],
    [String.raw`(?<![A-Za-z\d])(?<word>[A-Z]{1,5})-?(?<tail>\d{1,4})?(?![A-Za-z\d])`, capitals],
    [String.raw`${FREE}(?<n>${NUM})${END}`, (_, g) => amount(g.n as string)],
  ] as [string, (all: string, g: Groups) => string][]
).map(([pattern, say]) => [new RegExp(pattern, "gu"), say]);

/** The same letters in one consistent form: some keyboards store ោ and ើ as two signs. */
const clean = (s: string) => s.normalize("NFC").replaceAll("\u17c1\u17b6", "\u17c4").replaceAll("\u17c1\u17b8", "\u17be");

export function spellOut(text: string): string {
  let s = clean(text).replace(/[០-៩]/g, (c) => String(c.charCodeAt(0) - 0x17e0));
  for (const [pattern, say] of RULES) s = s.replace(pattern, (...m) => say(m[0] as string, m.at(-1) as Groups));
  return s;
}

const LONGEST = 160;

/** Sentences of a length that the voice handles well. */
export function sentences(text: string): string[] {
  const out: string[] = [];
  for (const line of text.replace(/\u200b/g, "").split(/(?<=[។៕!?\n])/)) {
    let rest = line.trim();
    while (rest.length > LONGEST) {
      // Khmer has no spaces between words, so a space is a natural pause.
      const space = Math.max(rest.lastIndexOf(" ", LONGEST), rest.lastIndexOf(",", LONGEST));
      let at = space > 20 ? space + 1 : LONGEST;
      // Never cut a letter from the signs that belong to it.
      while (space <= 20 && at > 20 && (/[\u17b6-\u17d3\u17dd]/.test(rest[at] ?? "") || rest[at - 1] === "\u17d2")) at--;
      out.push(rest.slice(0, at).trim());
      rest = rest.slice(at).trim();
    }
    if (/[\p{L}\p{N}]/u.test(rest)) out.push(rest);
  }
  return out;
}
