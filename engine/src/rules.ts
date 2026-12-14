import RULES from "./rules.json";
import { compact, norm, wordsRegex } from "./text";

export { RULES };
const RX = {
  submit: wordsRegex(RULES.SUBMIT_WORDS),
  next: wordsRegex(RULES.NEXT_WORDS),
  open: wordsRegex(RULES.OPEN_WORDS),
  sensitive: wordsRegex(RULES.SENSITIVE_WORDS),
  marketing: wordsRegex(RULES.MARKETING_WORDS),
  eeo: wordsRegex(RULES.EEO_WORDS),
  profileSave: wordsRegex(RULES.PROFILE_SAVE_WORDS),
};

export type ButtonKind = "submit" | "next" | "other";

/** Gönderim kelimesi her şeyden önce gelir (safety.py classify_button). */
export function classifyButton(text: string): ButtonKind {
  const t = norm(text);
  if (!t) return "other";
  if (RX.submit.test(t)) return "submit";
  if (RX.next.test(t)) return "next";
  return "other";
}

/** Profil modunda kaydet/paylaş/gönder kelimesi (gönderim kelimeleri dahil). */
export function isProfileSave(text: string): boolean {
  const t = norm(text);
  return !!t && (RX.profileSave.test(t) || RX.submit.test(t));
}

export function isOpenButton(text: string): boolean {
  return RX.open.test(norm(text));
}

export interface SensitiveMeta {
  type?: string; name?: string; id?: string; label?: string; placeholder?: string;
  autocomplete?: string; aria?: string;
}

export function isSensitive(m: SensitiveMeta): boolean {
  if ((m.type || "").toLowerCase() === "password") return true;
  if ((m.autocomplete || "").toLowerCase().includes("password")) return true;
  const blob = [m.name, m.id, m.label, m.placeholder, m.aria].map((x) => x || "").join(" ");
  if (RX.sensitive.test(norm(blob.replace(/[_-]/g, " ")))) return true;
  for (const v of [m.name, m.id]) {
    const c = compact(v);
    if (!c) continue;
    if (RULES.SENSITIVE_COMPACT.includes(c)) return true;
    if (RULES.SENSITIVE_COMPACT_PREFIX.some((p) => c.startsWith(p))) return true;
  }
  return false;
}

export function isMarketing(text: string): boolean {
  return RX.marketing.test(norm(text));
}

// (anahtar, katlanmış etiket kalıbı); filler.py FIELD_RULES. İlk eşleşen kazanır.
const FIELD_RULES: [string, string][] = [
  ["cover_letter", "cover letter|on yazi|onyazi|motivation letter|motivasyon mektubu|ust yazi"],
  ["preferred_name", "preferred (first )?name|name you.?d prefer|prefer(red)? us to (use|call)|what should we call you|tercih ettiginiz (ad|isim)|size nasil hitap"],
  ["why_company", "why .*(us|company|join|work|interested)|neden .*(sirket|biz|calismak|basvur)|motivation|motivasyon"],
  ["salary", "salary|maas|ucret|compensation|pay expectation"],
  ["notice_period", "notice period|ihbar"],
  ["start_date", "start date|when can you start|earliest start|baslangic|ne zaman basla|ise baslama|availability"],
  ["work_authorization", "authori[sz]|work permit|calisma izni|visa|sponsor"],
  ["relocation", "relocat|tasinma|tasinabilir"],
  ["remote", "remote|uzaktan|hybrid|hibrit|on.?site|ofisten"],
  ["years_experience", "years of experience|how many years|deneyim yili|kac yil"],
  ["how_heard", "how did you hear|where did you (hear|find)|nereden (duy|ogren)"],
  ["about", "about yourself|tell us about|kendinizden|kendinizi tanit"],
  ["linkedin", "linkedin"],
  ["github", "github"],
  ["portfolio", "portfolio|portfolyo|website|web site|personal site|kisisel site|url"],
  ["phone_country", "country code|ulke kodu|phone country|dial code"],
  ["email", "e-?mail|e-?posta|eposta"],
  ["phone", "phone|telefon|mobile|gsm|cep"],
  ["middle_name", "middle name|ikinci ad"],
  ["full_name", "full name|\\bad soyad|\\badiniz soyadiniz|\\badi soyadi|^name$|^your name|^isim soyisim|^ad ve soyad"],
  ["first_name", "first name|given name|forename|^ad$|^adi$|^adiniz|^isim$|^isminiz|first_?name|firstname"],
  ["last_name", "last name|surname|family name|soyad|last_?name|lastname"],
  ["postal_code", "postal|zip|posta kodu|postcode"],
  ["city", "\\bcity\\b|sehir|^il$|town"],
  ["district", "district|ilce"],
  ["country", "country|ulke"],
  ["location", "location|konum|where are you based|yasadiginiz yer"],
  ["address", "address|adres"],
  ["current_company", "current company|current employer|mevcut sirket|calistiginiz sirket"],
  ["headline", "current title|job title|headline|unvan"],
  ["university", "university|school|universite|okul"],
  ["degree", "degree|discipline|bolum|derece"],
  ["graduation_year", "graduation|mezuniyet"],
  ["pronouns", "pronoun|hitap"],
];
const COMPILED = FIELD_RULES.map(([k, p]) => [k, new RegExp(p)] as const);

export interface KeyMeta extends SensitiveMeta { context?: string }

function clean(b: string): string {
  return norm(b).replace(/[*:()?!.,]/g, " ").replace(/\s+/g, " ").trim();
}

export function matchKey(m: KeyMeta): string | null {
  const secondary = [m.aria, m.placeholder].map((x) => x || "").join(" ");
  const ids = ((m.name || "") + " " + (m.id || "")).replace(/[_\-[\]]/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
  for (const blob of [m.label || "", secondary, ids, m.context || ""]) {
    const b = clean(blob);
    if (!b) continue;
    for (const [k, rx] of COMPILED) if (rx.test(b)) return k;
  }
  const t = (m.type || "").toLowerCase();
  const ac = (m.autocomplete || "").toLowerCase();
  if (t === "email" || ac === "email") return "email";
  if (t === "tel" || ac === "tel") return "phone";
  const map: Record<string, string> = {
    "given-name": "first_name", "family-name": "last_name", name: "full_name", "postal-code": "postal_code",
    "country-name": "country", "address-level2": "city",
  };
  return map[ac] || null;
}

const SUCCESS_RX = [
  /thank(s| you) for (your )?(applying|application|interest|submitting)/,
  /application (has been |was )?(successfully )?(submitted|received|sent)/,
  /(we('ve| have)|we) received your application/,
  /your application (has been|was) (submitted|sent|received)/,
  /successfully (submitted|applied)/,
  /basvurunuz (alinmistir|alindi|iletildi|basariyla|tamamlandi|gonderildi|tarafimiza ulasti)/,
  /basvurunuz icin tesekkur/,
  /basariyla basvurdunuz|basvuru(nuz)? basariyla/,
];

export function isSuccessText(text: string): boolean {
  const t = norm(text);
  return SUCCESS_RX.some((r) => r.test(t));
}

/** Gönüllü kimlik (EEO) sorusu: yapay zekaya sorulmaz, tahmin/ilk seçenek yok; yalnız kayıtlı cevap (safety.py is_eeo). */
export function isEeo(text: string): boolean {
  const t = text || "";
  return RX.eeo.test(norm(t.replace(/[_-]/g, " "))) || RX.eeo.test(norm(t));
}
