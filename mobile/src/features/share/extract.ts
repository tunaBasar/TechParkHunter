/** Paylaşılan metinden ilk http(s) adresini ve başlığı çıkarır. Saf fonksiyonlar. */
export type Shared = { url: string; title?: string; text?: string };

const URL_RE = /https?:\/\/[^\s<>"'`]+/i;
const TRAIL = /[)\]}>.,;:!?'"”’»]+$/;

/** Metindeki ilk http(s) adresi; yoksa null. Sondaki noktalama atılır. */
export function firstUrl(text: string | null | undefined): string | null {
  const m = (text ?? '').match(URL_RE);
  if (!m) return null;
  let u = m[0].replace(TRAIL, '');
  // Parantezli adreslerde dengeli kapanış korunur.
  if (m[0].endsWith(')') && (u.match(/\(/g) ?? []).length > (u.match(/\)/g) ?? []).length) u = m[0];
  try {
    const p = new URL(u);
    return p.protocol === 'http:' || p.protocol === 'https:' ? u : null;
  } catch {
    return null;
  }
}

/** Başlık: açık başlık varsa o, yoksa adresten önceki ilk anlamlı satır. */
export function sharedTitle(text: string | null | undefined, subject?: string | null): string | undefined {
  const s = (subject ?? '').trim();
  if (s && !/^https?:\/\//i.test(s)) return s.slice(0, 200);
  const before = (text ?? '').split(URL_RE)[0] ?? '';
  const line = before
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean)
    .pop();
  return line ? line.slice(0, 200) : undefined;
}

/** Paylaşım niyetinden save-url gövdesi. Adres yoksa null. */
export function parseShared(input: { text?: string | null; webUrl?: string | null; title?: string | null }): Shared | null {
  const url = firstUrl(input.webUrl) ?? firstUrl(input.text);
  if (!url) return null;
  const out: Shared = { url };
  const title = sharedTitle(input.text, input.title);
  if (title) out.title = title;
  const text = (input.text ?? '').trim();
  if (text) out.text = text.slice(0, 4000);
  return out;
}
