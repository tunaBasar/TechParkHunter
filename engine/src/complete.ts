/**
 * Form tamamlık raporu (`fill_result.complete`). Saf hesap: sayfaya yazmaz, olay üretmez.
 *
 * Toplu başvuruda motorun kendisi gönderebilmesi için hepsi şart (WORKER_RULES "Toplu başvuru"):
 * zorunlu alanlar dolu, cevapsız zorunlu soru yok, zorunlu dosya alanı dolu, görünür captcha/doğrulama yok,
 * giriş duvarı yok, şifre/TC isteyen zorunlu alan yok, işaretlenmemiş zorunlu onay (KVKK/şartlar) kutusu yok.
 * Engeller kullanıcıya tek satırda gösterilen kısa Türkçe adlardır ("Ülke", "KVKK onayı", "2 soru").
 */
import { deepAll, isVisible } from "./dom";
import { fieldValue, type Field, type Scan } from "./fields";
import { isMarketing } from "./rules";
import { norm } from "./text";

export interface Complete { ok: boolean; blockers: string[] }

/** Profil alanı anahtarı -> kısa Türkçe ad. Burada olmayan anahtarlar "soru" sayılır. */
export const KEY_TR: Record<string, string> = {
  country: "Ülke", city: "Şehir", district: "İlçe", location: "Konum", address: "Adres", postal_code: "Posta kodu",
  phone: "Telefon", phone_country: "Ülke kodu", email: "E-posta", first_name: "Ad", last_name: "Soyad",
  middle_name: "İkinci ad", full_name: "Ad soyad", preferred_name: "Tercih edilen ad", linkedin: "LinkedIn",
  github: "GitHub", portfolio: "Portfolyo", university: "Üniversite", degree: "Bölüm", graduation_year: "Mezuniyet yılı",
  current_company: "Mevcut şirket", headline: "Unvan", cover_letter: "Ön yazı",
};

const KVKK_RX = /kvkk|kisisel veri|aydinlatma|acik riza|gdpr|personal data|data protection/;
const TERMS_RX = /sartlar|kosullar|sozlesme|terms|conditions|privacy|gizlilik|policy|politika|consent|agree|kabul|onayliyorum|onay veriyorum/;
const ID_RX = /\btc\b|t c |kimlik|tckn|national|identity|ssn|social security/;
const LOGIN_PATH = /(^|\/)(log[-_]?in|sign[-_]?in|giris(-yap)?|oturum(-ac)?|auth|sso)(\/|$|\.|\?)/i;

/** Görünür doğrulama: reCAPTCHA (görünür kutu ya da challenge), hCaptcha, Cloudflare (Turnstile / ara sayfa). */
export function challengeVisible(doc: Document): boolean {
  for (const f of deepAll(doc, "iframe") as HTMLIFrameElement[]) {
    if (!isVisible(f)) continue;
    const src = (f.getAttribute("src") || "").toLowerCase();
    const title = norm(f.getAttribute("title") || "");
    if (/recaptcha\/(api2|enterprise)\/bframe/.test(src)) return true; // resim seçme penceresi
    if (/recaptcha\/(api2|enterprise)\/anchor/.test(src) && !/size=invisible/.test(src)) return true; // "Ben robot değilim"
    if (/hcaptcha\.com/.test(src) || /hcaptcha/.test(title)) return true;
    if (/challenges\.cloudflare\.com/.test(src) || /cloudflare/.test(title)) return true;
  }
  const SEL = ".g-recaptcha, .h-captcha, [data-hcaptcha-widget-id], .cf-turnstile, #challenge-form, #challenge-stage, #cf-challenge-running, .cf-browser-verification";
  for (const el of deepAll(doc, SEL)) {
    if (!isVisible(el)) continue;
    if (el.classList.contains("g-recaptcha") && (el.getAttribute("data-size") || "").toLowerCase() === "invisible") continue;
    return true;
  }
  return false;
}

/** Giriş duvarı: görünür şifre alanı ya da giriş adresi. */
export function loginWall(doc: Document, url: string): boolean {
  for (const el of deepAll(doc, "input[type=password]")) if (isVisible(el)) return true;
  try { return LOGIN_PATH.test(new URL(url).pathname); } catch { return false; }
}

function consentName(label: string): string {
  const t = norm(label);
  if (KVKK_RX.test(t)) return "KVKK onayı";
  if (TERMS_RX.test(t)) return "Şartlar onayı";
  return "Onay kutusu";
}

export interface CompleteInput {
  doc: Document;
  url: string;
  scan: Scan | null;
  /** Motor hâlâ dolduruyor (açılır liste işleri). */
  busy: boolean;
  sensitive(f: Field): boolean;
  /** Profil anahtarı (adaptör ya da genel eşleme), yoksa null. */
  keyFor(f: Field): string | null;
  /** Dosya alanının türü (motorun kararı). */
  fileKind(f: Field): "cv" | "cover_letter" | null;
  /** Motor dosyayı koymayı denedi ve olmadı (accept uyuşmazlığı vb.). */
  fileFailed(f: Field): boolean;
}

export function computeComplete(i: CompleteInput): Complete {
  const out: string[] = [];
  const add = (x: string) => { if (!out.includes(x)) out.push(x); };
  if (i.busy) add("Dolduruluyor");
  if (challengeVisible(i.doc)) add("Doğrulama");
  if (loginWall(i.doc, i.url)) add("Giriş");
  const s = i.scan;
  if (!s || !s.present) {
    add("Form yok");
    return { ok: false, blockers: out };
  }
  let questions = 0;
  for (const f of s.fields) {
    const blob = [f.label, f.name, f.id, f.placeholder, f.aria].join(" ");
    if (i.sensitive(f)) {
      // Şifre ve TC asla doldurulmaz: zorunluysa form motorla tamamlanamaz.
      if (f.required) add((f as any).password ? "Şifre" : ID_RX.test(norm(blob.replace(/[_.-]/g, " "))) ? "TC kimlik" : "Hassas alan");
      continue;
    }
    if (f.type === "checkbox") {
      const checked = f.group ? f.group.some((x) => x.checked) : (f.el as HTMLInputElement).checked;
      if (checked) continue;
      const text = blob + " " + (f.options || []).join(" ");
      if (isMarketing(text)) continue; // pazarlama kutusu kapalı kalır, engel değil
      const t = norm(text);
      // Onay kutusu kullanıcınındır: zorunluysa ya da KVKK/şartlar onayıysa engeldir.
      if (f.required || KVKK_RX.test(t) || TERMS_RX.test(t)) add(consentName(text));
      continue;
    }
    if (f.type === "file") {
      const kind = i.fileKind(f);
      const empty = !fieldValue(f);
      // Ön yazı dosyası yalnız zorunluysa engeldir (partide ön yazı peşin üretilmez, isteğe bağlı alan boş kalır).
      if (kind === "cover_letter") { if (f.required && (empty || i.fileFailed(f))) add("Ön yazı"); continue; }
      if ((f.required && empty) || i.fileFailed(f) || (kind === "cv" && empty)) add("CV dosyası");
      continue;
    }
    if (!f.required || fieldValue(f).trim()) continue;
    const name = KEY_TR[i.keyFor(f) || ""];
    if (name) add(name);
    else questions++;
  }
  if (questions) add(`${questions} soru`);
  return { ok: out.length === 0, blockers: out };
}
