/**
 * Site profilleri: sunucu paketi (Zod), ekran bölümleri, motor profile_fill/profile_result mesajları (saf, birim testli).
 * Sözleşme: docs/api_contract.md "Site profilleri". Kullanıcıya özel değer yok; adresler genel düzenleme sayfaları.
 */
import { z } from 'zod';

export const PROFILE_SITES = ['linkedin', 'indeed', 'kariyernet'] as const;
export type ProfileSite = (typeof PROFILE_SITES)[number];

export const SITE_LABEL: Record<ProfileSite, string> = { linkedin: 'LinkedIn', indeed: 'Indeed', kariyernet: 'Kariyer.net' };

/** Profil düzenleme sayfaları: sabit, genel adresler. */
export const PROFILE_URL: Record<ProfileSite, string> = {
  linkedin: 'https://www.linkedin.com/in/me/edit/forms/intro/',
  indeed: 'https://profile.indeed.com/',
  kariyernet: 'https://www.kariyer.net/ozgecmis',
};

export const isProfileSite = (s: unknown): s is ProfileSite => typeof s === 'string' && (PROFILE_SITES as readonly string[]).includes(s);

const str = z.string().catch('');
const Obj = z.record(z.string(), z.unknown()).catch({});

export const ProfilePack = z
  .object({
    site: z.string(),
    lang: str,
    created_at: str,
    fields: Obj,
    removed: z.array(z.object({ section: str, text: str, reasons: z.array(z.string()).catch([]) }).loose()).catch([]),
    cv: z
      .object({ available: z.boolean().catch(false), url: str, filename: str, reason: str })
      .loose()
      .catch({ available: false, url: '', filename: '', reason: '' }),
  })
  .loose();
export type ProfilePack = z.infer<typeof ProfilePack>;

export type TextSection = { key: string; label: string; text: string };
export type EntryCard = { title: string; sub: string; dates: string; text: string };
export type Sections = { texts: TextSection[]; experiences: EntryCard[]; education: EntryCard[]; skills: string[]; languages: string[] };

const s = (v: unknown) => (typeof v === 'string' ? v.trim() : '');
const arr = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter((x) => x && typeof x === 'object') : []) as Record<string, unknown>[];
const dates = (a: unknown, b: unknown) => {
  const x = s(a);
  const y = s(b);
  if (!x && !y) return '';
  return `${x || '?'} - ${y || 'devam'}`;
};

/** Paketi ekrandaki bölümlere çevirir. Site alan adları farklı, kartlar aynı biçim. */
export function sectionsOf(site: ProfileSite, f: Record<string, unknown>): Sections {
  if (site === 'kariyernet') {
    const ozet = s(f.ozet) || s(f.hakkimda);
    return {
      texts: ozet ? [{ key: 'ozet', label: 'Özet', text: ozet }] : [],
      experiences: arr(f.deneyimler).map((e) => ({ title: s(e.pozisyon), sub: s(e.firma), dates: dates(e.baslangic, e.bitis), text: s(e.aciklama) })),
      education: arr(f.egitim).map((e) => ({ title: s(e.okul), sub: [s(e.derece), s(e.bolum)].filter(Boolean).join(', '), dates: dates(e.baslangic, e.bitis), text: '' })),
      skills: (Array.isArray(f.yetenekler) ? f.yetenekler : []).map(s).filter(Boolean),
      languages: arr(f.yabanci_diller).map((l) => [s(l.dil), s(l.seviye)].filter(Boolean).join(' ')).filter(Boolean),
    };
  }
  const texts: TextSection[] = [];
  if (s(f.headline)) texts.push({ key: 'headline', label: 'Başlık', text: s(f.headline) });
  const about = site === 'linkedin' ? s(f.about) : s(f.summary);
  if (about) texts.push({ key: site === 'linkedin' ? 'about' : 'summary', label: site === 'linkedin' ? 'Hakkında' : 'Özet', text: about });
  return {
    texts,
    experiences: arr(f.experiences).map((e) => ({ title: s(e.title), sub: s(e.company), dates: dates(e.start, e.end), text: s(e.description) })),
    education: arr(f.education).map((e) => ({ title: s(e.school), sub: [s(e.degree), s(e.field)].filter(Boolean).join(', '), dates: dates(e.start, e.end), text: '' })),
    skills: (Array.isArray(f.skills) ? f.skills : []).map(s).filter(Boolean),
    languages: [],
  };
}

/** Kartın kopyalanacak metni. */
export const cardText = (c: EntryCard) => [c.title, c.sub, c.dates, c.text].filter(Boolean).join('\n');

// ---- motor ----

export const ProfileResultMsg = z.object({
  v: z.literal(1),
  type: z.literal('profile_result'),
  site: str,
  filled: z.array(z.object({ field: z.string(), label: str }).loose()).catch([]),
  skipped: z.array(z.object({ field: z.string(), reason: str }).loose()).catch([]),
});
export type ProfileResult = z.infer<typeof ProfileResultMsg>;

const HelloLite = z.object({ v: z.literal(1), type: z.literal('hello'), form: z.unknown().nullable().catch(null) }).loose();
const ErrorLite = z.object({ v: z.literal(1), type: z.literal('error'), message: str }).loose();

export type ProfileEngineMsg =
  | { type: 'hello'; hasForm: boolean }
  | { type: 'profile_result'; result: ProfileResult }
  | { type: 'error'; message: string };

export function parseProfileMsg(data: string): ProfileEngineMsg | null {
  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  const r = ProfileResultMsg.safeParse(raw);
  if (r.success) return { type: 'profile_result', result: r.data };
  const h = HelloLite.safeParse(raw);
  if (h.success) return { type: 'hello', hasForm: h.data.form != null };
  const e = ErrorLite.safeParse(raw);
  if (e.success) return { type: 'error', message: e.data.message };
  return null;
}

export type FileBlob = { kind: 'cv'; name: string; mime: string; base64: string };
export type ProfileFillCmd = { v: 1; type: 'profile_fill'; site: ProfileSite; pack: ProfilePack; files: FileBlob[] };
export const profileFillCmd = (site: ProfileSite, pack: ProfilePack, files: FileBlob[]): string =>
  JSON.stringify({ v: 1, type: 'profile_fill', site, pack, files } satisfies ProfileFillCmd);

/** Sayfa boyunca biriken sonuç: dolan alanlar birleşir, atlananlardan dolanlar düşer. */
export type Tally = { filled: string[]; skipped: { field: string; reason: string }[] };
export const EMPTY_TALLY: Tally = { filled: [], skipped: [] };

export function addResult(t: Tally, r: ProfileResult): Tally {
  const filled = [...t.filled];
  for (const f of r.filled) if (!filled.includes(f.field)) filled.push(f.field);
  const skipped: Tally['skipped'] = [];
  for (const x of [...r.skipped, ...t.skipped]) {
    if (filled.includes(x.field)) continue;
    if (skipped.some((y) => y.field === x.field)) continue;
    skipped.push({ field: x.field, reason: x.reason });
  }
  return { filled, skipped };
}

export const resultLine = (n: number) => `${n} alan dolduruldu. Kaydetmeyi sen yap.`;

const FIELD_LABEL: Record<string, string> = {
  headline: 'Başlık',
  about: 'Hakkında',
  summary: 'Özet',
  ozet: 'Özet',
  skill: 'Beceriler',
  skills: 'Beceriler',
  cv: 'CV dosyası',
  title: 'Pozisyon',
  company: 'Firma',
  exp_description: 'Deneyim açıklaması',
  exp_start: 'Deneyim başlangıcı',
  exp_end: 'Deneyim bitişi',
  school: 'Okul',
  degree: 'Derece',
  field: 'Bölüm',
  edu_start: 'Eğitim başlangıcı',
  edu_end: 'Eğitim bitişi',
  description: 'Açıklama',
  date_start: 'Başlangıç',
  date_end: 'Bitiş',
};

const REASON_LABEL: Record<string, string> = {
  tek_tek_ekle: 'Tek tek ekle',
  paket_bos: 'Pakette yok',
  zaten_dolu: 'Zaten dolu',
  alan_yok: 'Sayfada yok',
  secenek_yok: 'Seçenek yok',
  bicim: 'Biçim uymadı',
  bolum_belirsiz: 'Bölüm belirsiz',
  cv_yok: 'CV yok',
  dosya_turu: 'Dosya türü uymadı',
  dosya_yazilamadi: 'Dosya eklenemedi',
  bilinmeyen_site: 'Site tanınmadı',
};

export const fieldLabel = (f: string) => FIELD_LABEL[f] ?? f;
export const reasonLabel = (r: string) => REASON_LABEL[r] ?? 'Güvenlik nedeniyle atlandı';
