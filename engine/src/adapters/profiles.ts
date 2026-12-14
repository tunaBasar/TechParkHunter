/**
 * Site profili düzenleme sayfaları (profileFill): etiket/aria/placeholder/name eşlemeleri.
 * Desenler katlanmış (fold: küçük harf, Türkçe harfler ASCII) metne uygulanır. Sıra önemli: ilk eşleşen kazanır.
 * Bölüm (deneyim/eğitim) çakışan alanlarda (başlangıç/bitiş tarihi) kapsayıcı formun metninden anlaşılır.
 */
export type ProfileSite = "linkedin" | "indeed" | "kariyernet";
export type ProfileField =
  | "headline" | "about" | "skill" | "languages"
  | "exp_title" | "exp_company" | "exp_location" | "exp_start" | "exp_end" | "exp_description"
  | "edu_school" | "edu_degree" | "edu_field" | "edu_start" | "edu_end"
  | "date_start" | "date_end" | "description";

export interface ProfileRule { field: ProfileField; rx: RegExp }

const EXP_CTX = /experience|deneyim|position|is tecrubesi|company|firma|sirket/;
const EDU_CTX = /education|egitim|school|okul|universite|degree/;
export const SECTION_CTX = { exp: EXP_CTX, edu: EDU_CTX };

// Ortak bölüm alanları (çoklu kayıt formları). Tarih/açıklama bölüme göre çözülür.
const SECTION_RULES: ProfileRule[] = [
  { field: "edu_school", rx: /\bschool\b|\buniversity\b|okul|universite/ },
  { field: "edu_field", rx: /field of study|\bbolum|\bmajor\b|study field/ },
  { field: "edu_degree", rx: /\bdegree\b|derece|egitim seviyesi|diploma/ },
  { field: "exp_company", rx: /\bcompany\b|organization|employer|firma|sirket|kurum adi|isveren/ },
  { field: "exp_location", rx: /\blocation\b|konum|\bsehir\b/ },
  { field: "date_start", rx: /start (date|year|month)|from\b|baslangic|baslama/ },
  { field: "date_end", rx: /end (date|year|month)|\bto\b|bitis|ayrilis/ },
];

export const PROFILE_RULES: Record<ProfileSite, ProfileRule[]> = {
  // Profil düzenleme diyalogları: "Edit intro" (Headline), "Edit about" (About/Summary), "Add skill", deneyim/eğitim.
  linkedin: [
    { field: "headline", rx: /\bheadline\b|profil basligi|^baslik\b/ },
    { field: "about", rx: /\babout\b|\bsummary\b|hakkinda|^ozet\b/ },
    { field: "skill", rx: /\bskills?\b|beceri|yetenek/ },
    { field: "exp_title", rx: /^title\b|\bjob title\b|\bposition\b|unvan|pozisyon/ },
    ...SECTION_RULES,
    { field: "description", rx: /description|aciklama/ },
  ],
  // Indeed profil / CV (resume) sayfası.
  indeed: [
    { field: "headline", rx: /\bheadline\b|^baslik\b|desired job title|profil basligi/ },
    { field: "about", rx: /\bsummary\b|\babout\b|ozet|hakkinda/ },
    { field: "skill", rx: /\bskills?\b|beceri|yetenek/ },
    { field: "exp_title", rx: /\bjob title\b|^title\b|unvan|pozisyon/ },
    ...SECTION_RULES,
    { field: "description", rx: /description|\bduties\b|aciklama/ },
  ],
  // Kariyer.net özgeçmiş düzenleme alanları.
  kariyernet: [
    { field: "about", rx: /\bozet\b|hakkimda|kendinizden bahsedin|ozgecmis ozeti/ },
    { field: "headline", rx: /ozgecmis basligi|profil basligi|^baslik\b/ },
    { field: "languages", rx: /yabanci dil|\bdil\b|language/ },
    { field: "skill", rx: /yetenek|beceri|yetkinlik|bilgisayar bilgisi|skill/ },
    { field: "exp_title", rx: /pozisyon|unvan|gorev adi/ },
    ...SECTION_RULES,
    { field: "description", rx: /is tanimi|aciklama|gorev ve sorumluluk/ },
  ],
};

/** Paketteki alanlar (sunucu sözleşmesi) ortak biçime. */
export interface ProfileExperience { title?: string; company?: string; location?: string; start?: string; end?: string; description?: string }
export interface ProfileEducation { school?: string; degree?: string; field?: string; start?: string; end?: string }
export interface NormalizedPack {
  headline: string; about: string; skills: string[]; languages: string[];
  experience: ProfileExperience | null; education: ProfileEducation | null;
}

const s = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "").trim();
const arr = (v: unknown): any[] => (Array.isArray(v) ? v : []);
const pick = (o: any, ...keys: string[]) => { for (const k of keys) { const x = s(o && o[k]); if (x) return x; } return ""; };

export const LIMITS: Partial<Record<ProfileSite, Partial<Record<ProfileField, number>>>> = {
  linkedin: { headline: 220, about: 2600, exp_description: 2000 },
};

export function normalizePack(pack: any, site: ProfileSite, expIndex = 0, eduIndex = 0): NormalizedPack {
  const p = pack && typeof pack === "object" ? pack : {};
  const exps = arr(site === "kariyernet" ? (p.deneyimler ?? p.experiences) : p.experiences);
  const edus = arr(site === "kariyernet" ? (p.egitim ?? p.education) : p.education);
  const e = exps[expIndex];
  const d = edus[eduIndex];
  const skills = arr(site === "kariyernet" ? (p.yetenekler ?? p.skills) : p.skills).map((x) => (typeof x === "object" ? pick(x, "name", "ad") : s(x))).filter(Boolean);
  const languages = arr(p.yabanci_diller ?? p.languages).map((x) => {
    if (typeof x !== "object" || !x) return s(x);
    const name = pick(x, "dil", "language", "name");
    const lvl = pick(x, "seviye", "level");
    return name && lvl ? `${name} (${lvl})` : name;
  }).filter(Boolean);
  return {
    headline: pick(p, "headline", "baslik"),
    about: site === "indeed" ? pick(p, "summary", "about") : site === "kariyernet" ? pick(p, "ozet", "hakkimda", "about", "summary") : pick(p, "about", "summary"),
    skills, languages,
    experience: e && typeof e === "object" ? {
      title: pick(e, "title", "pozisyon", "unvan"), company: pick(e, "company", "firma", "sirket"),
      location: pick(e, "location", "sehir", "konum"),
      start: pick(e, "start", "baslangic"), end: pick(e, "end", "bitis"), description: pick(e, "description", "aciklama"),
    } : null,
    education: d && typeof d === "object" ? {
      school: pick(d, "school", "okul", "universite"), degree: pick(d, "degree", "derece"),
      field: pick(d, "field", "bolum"), start: pick(d, "start", "baslangic"), end: pick(d, "end", "bitis"),
    } : null,
  };
}
