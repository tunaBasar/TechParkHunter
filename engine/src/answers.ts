import { norm, normQuestion } from "./text";

const YES = ["yes", "evet", "true", "y", "var", "uygun", "olumlu"];
const NO = ["no", "hayir", "false", "n", "yok", "olumsuz"];
const COUNTRY_TR = ["turkey", "turkiye", "tr", "republic of turkey", "turkiye cumhuriyeti"];
const PLACEHOLDER = /^(select|seciniz|secin|choose|lutfen|please|--|-)/;

/** Değeri seçeneklerden birine eşler; bulunamazsa -1. */
export function matchOption(options: string[], value: string): number {
  const v = norm(value);
  if (!v) return -1;
  const opts = options.map((o) => norm(o));
  let i = opts.indexOf(v);
  if (i >= 0) return i;
  for (const set of [YES, NO, COUNTRY_TR]) {
    if (set.includes(v)) {
      i = opts.findIndex((o) => set.includes(o) || set.some((w) => w.length > 2 && new RegExp(`(^|\\W)${w}(\\W|$)`).test(o)));
      if (i >= 0) return i;
    }
  }
  i = opts.findIndex((o) => o && !PLACEHOLDER.test(o) && o.length >= 2 && (o.includes(v) || (v.includes(o) && o.length >= 3)));
  return i;
}

export function localize(value: string, lang: string): string {
  const v = norm(value);
  const en = /^en/i.test(lang || "");
  if (YES.includes(v)) return en ? "Yes" : "Evet";
  if (NO.includes(v)) return en ? "No" : "Hayır";
  if (COUNTRY_TR.includes(v)) return en ? "Turkey" : "Türkiye";
  return value;
}

export interface QA { question: string; value: string }

/** Normalize soru eşlemesi: önce tam eşleşme, sonra uzun sorularda kapsama. */
export class AnswerBook {
  private exact = new Map<string, string>();
  private list: [string, string][] = [];
  add(question: string | null | undefined, value: string | null | undefined) {
    const q = normQuestion(question);
    const val = (value ?? "").toString().trim();
    if (!q || !val) return;
    if (!this.exact.has(q)) this.exact.set(q, val);
    this.list.push([q, val]);
  }
  find(label: string): string | null {
    const q = normQuestion(label);
    if (!q) return null;
    const e = this.exact.get(q);
    if (e) return e;
    if (q.length < 12) return null;
    for (const [k, v] of this.list) {
      if (k.length >= 12 && (q.includes(k) || k.includes(q))) return v;
    }
    return null;
  }
  get size() { return this.list.length; }
}

/** Açılır liste için katı eşleme: normalize birebir ya da aynı eş anlamlı küme (evet/hayır, Türkiye). */
export function matchOptionStrict(options: string[], value: string): number {
  const v = norm(value);
  if (!v) return -1;
  const opts = options.map((o) => norm(o));
  const i = opts.indexOf(v);
  if (i >= 0) return i;
  for (const set of [YES, NO, COUNTRY_TR]) {
    if (set.includes(v)) { const j = opts.findIndex((o) => set.includes(o)); if (j >= 0) return j; }
  }
  return -1;
}
