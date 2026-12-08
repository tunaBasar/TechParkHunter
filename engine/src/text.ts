// Türkçe uyumlu katlama: backend/app/ats/engine.py `fold` ile aynı davranış.
const ASCII: Record<string, string> = {
  "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u", "é": "e",
  "è": "e", "á": "a", "à": "a", "ó": "o", "í": "i", "ú": "u", "ä": "a", "ë": "e", "ï": "i", "ñ": "n",
};

export function fold(text: string | null | undefined): string {
  let t = (text || "").replace(/İ/g, "i").replace(/I/g, "ı").toLowerCase();
  t = t.replace(/[^\x00-\x7f]/g, (ch) => {
    if (ASCII[ch]) return ASCII[ch];
    const base = ch.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    return base.slice(0, 1) || ch;
  });
  return t;
}

export function norm(text: string | null | undefined): string {
  return fold(text).replace(/\s+/g, " ").trim();
}

function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function wordsRegex(words: string[]): RegExp {
  const alts = words.map((w) => esc(norm(w))).filter(Boolean);
  return new RegExp("(?<![a-z0-9])(?:" + alts.join("|") + ")(?![a-z0-9])");
}

/** Soru metnini kayıtlı cevap eşlemesi için normalize eder. */
export function normQuestion(q: string | null | undefined): string {
  return norm(q)
    .replace(/\((required|zorunlu|optional|istege bagli)\)/g, " ")
    .replace(/[*:?!.,;"'()\[\]]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function compact(s: string | null | undefined): string {
  return fold(s).replace(/[^a-z0-9]/g, "");
}

/** innerText jsdom'da yok; textContent'e düşer ve boşlukları toplar. */
export function textOf(el: Element | null | undefined): string {
  if (!el) return "";
  const he = el as HTMLElement;
  const raw = typeof he.innerText === "string" ? he.innerText : el.textContent || "";
  return raw.replace(/\s+/g, " ").trim();
}
