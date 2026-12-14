/**
 * Profil doldurma modu: LinkedIn / Indeed / Kariyer.net profil düzenleme sayfalarında görünen alanları
 * sunucunun hazırladığı paketle (yalnız Hayat Belgesi olguları) doldurur, dosya girişine CV'yi ekler.
 *
 * Kurallar:
 * - HİÇBİR öğeye tıklamaz: Kaydet/Save/Gönder/Submit/Paylaş/Post/Yayınla kullanıcıya kalır. Yeni kayıt açmak için
 *   "Ekle" düğmesine de basmaz; yalnız görünür (açık) form doldurulur.
 * - Her yazma `safe.checkProfileTarget` kapısından geçer (buton, onay kutusu, şifre/TC alanı reddedilir).
 * - Dolu alanın üstüne yazmaz (opts.overwrite hariç). Enter'a basılmaz.
 * - CV dosyası başvuru akışıyla aynı yoldan (files.specToFile + acceptsFile + dom.writeFiles) eklenir.
 */
import { LIMITS, normalizePack, PROFILE_RULES, SECTION_CTX, type NormalizedPack, type ProfileField, type ProfileSite } from "./adapters/profiles";
import { matchOption } from "./answers";
import { byId, deepAll, isRenderedLoose, isVisible, writeFiles, writeValue } from "./dom";
import { cleanLabel } from "./fields";
import { acceptsFile, specToFile, type FileSpec } from "./files";
import { checkProfileTarget } from "./safe";
import { fold } from "./text";

export type { ProfileSite };
export const PROFILE_SITES: ProfileSite[] = ["linkedin", "indeed", "kariyernet"];

export interface ProfileFillOptions {
  /** Kök (varsayılan: document). */
  root?: Document | Element;
  /** Ana CV ve diğer dosyalar (başvuru `fill.files` ile aynı biçim). */
  files?: FileSpec[];
  /** Dolu alanın üstüne yaz (varsayılan false). */
  overwrite?: boolean;
  /** Açık deneyim/eğitim formu paketteki hangi kayıt (varsayılan 0). */
  experience_index?: number;
  education_index?: number;
}
export interface ProfileFilled { field: string; label: string }
export interface ProfileSkipped { field: string; reason: string }
export interface ProfileFillResult { site: ProfileSite; filled: ProfileFilled[]; skipped: ProfileSkipped[] }

type Ctl = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
const TEXTISH = new Set(["", "text", "search", "url", "email", "tel", "number", "date", "month"]);

function labelsOf(el: Element): string[] {
  const out: string[] = [];
  const id = el.getAttribute("id");
  if (id) {
    const root = el.getRootNode() as Document | ShadowRoot;
    for (const l of Array.from(root.querySelectorAll("label"))) if (l.getAttribute("for") === id) out.push(cleanLabel(l));
  }
  const wrap = el.closest("label");
  if (wrap) out.push(cleanLabel(wrap));
  const aria = el.getAttribute("aria-label");
  if (aria) out.push(aria);
  for (const ref of (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)) {
    const n = byId(el, ref);
    if (n) out.push(cleanLabel(n));
  }
  const ph = el.getAttribute("placeholder");
  if (ph) out.push(ph);
  for (const a of ["name", "id"]) {
    const v = el.getAttribute(a);
    if (v) out.push(v.replace(/[_\-[\]]+/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2"));
  }
  return out.map((x) => x.replace(/\s+/g, " ").trim()).filter(Boolean);
}

function classify(site: ProfileSite, texts: string[]): ProfileField | null {
  const folded = texts.map((t) => fold(t).replace(/[*:]+/g, " ").replace(/\s+/g, " ").trim());
  for (const r of PROFILE_RULES[site]) if (folded.some((t) => r.rx.test(t))) return r.field;
  return null;
}

function sectionBox(el: Element): Element | null {
  return el.closest("fieldset, form, [role=dialog], dialog, section, [data-section]");
}

const EXP_FIELDS = new Set<ProfileField>(["exp_title", "exp_company", "exp_location"]);
const EDU_FIELDS = new Set<ProfileField>(["edu_school", "edu_degree", "edu_field"]);

function valueFor(f: ProfileField, p: NormalizedPack, site: ProfileSite, multi: boolean): string {
  const e = p.experience || {};
  const d = p.education || {};
  let v = "";
  switch (f) {
    case "headline": v = p.headline; break;
    case "about": v = p.about; break;
    case "skill": v = multi ? p.skills.join(", ") : p.skills[0] || ""; break;
    case "languages": v = p.languages.join(", "); break;
    case "exp_title": v = e.title || ""; break;
    case "exp_company": v = e.company || ""; break;
    case "exp_location": v = e.location || ""; break;
    case "exp_start": v = e.start || ""; break;
    case "exp_end": v = e.end || ""; break;
    case "exp_description": v = e.description || ""; break;
    case "edu_school": v = d.school || ""; break;
    case "edu_degree": v = d.degree || ""; break;
    case "edu_field": v = d.field || ""; break;
    case "edu_start": v = d.start || ""; break;
    case "edu_end": v = d.end || ""; break;
    default: v = "";
  }
  const lim = LIMITS[site]?.[f];
  return lim && v.length > lim ? v.slice(0, lim) : v;
}

/** Tarihi girdi tipine uydurur (YYYY, YYYY-MM, YYYY-MM-DD). Uymuyorsa "". */
function fitDate(el: Ctl, v: string): string {
  const t = (el as HTMLInputElement).type;
  const m = /^(\d{4})(?:[-./](\d{1,2}))?(?:[-./](\d{1,2}))?$/.exec(v.trim());
  if (t === "month") return m && m[2] ? `${m[1]}-${m[2].padStart(2, "0")}` : "";
  if (t === "date") return m && m[2] && m[3] ? `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}` : "";
  return v;
}

/**
 * Profil sayfasını doldurur. `pack`: sunucunun `GET /api/profiles/{site}` paketi. Tıklama yok.
 * Dönüş: doldurulan alanlar ve dolduramadıkları (neden: paket_bos, zaten_dolu, alan_yok, tek_tek_ekle,
 * secenek_yok, bicim, bolum_belirsiz, cv_yok, dosya_turu, dosya_yazilamadi, ya da güvenlik kapısı nedeni).
 */
export function profileFill(pack: unknown, site: ProfileSite, opts: ProfileFillOptions = {}): ProfileFillResult {
  const result: ProfileFillResult = { site, filled: [], skipped: [] };
  if (!PROFILE_SITES.includes(site)) { result.skipped.push({ field: "*", reason: "bilinmeyen_site" }); return result; }
  const root: Document | Element = opts.root || document;
  const doc = (root as any).nodeType === 9 ? (root as Document) : (root as Element).ownerDocument;
  const w = doc.defaultView || window;
  const p = normalizePack(pack, site, opts.experience_index || 0, opts.education_index || 0);
  const skip = (field: string, reason: string) => {
    if (!result.skipped.some((x) => x.field === field && x.reason === reason)) result.skipped.push({ field, reason });
  };

  // 1) Görünür alanları sınıflandır.
  const ctls = (deepAll(root, "input, textarea, select") as Ctl[]).filter((el) => {
    if (el.tagName === "INPUT" && !TEXTISH.has(((el as HTMLInputElement).type || "").toLowerCase())) return false;
    return isVisible(el);
  });
  const found: { el: Ctl; field: ProfileField; label: string }[] = [];
  for (const el of ctls) {
    const texts = labelsOf(el);
    const field = classify(site, texts);
    if (field) found.push({ el, field, label: texts[0] || field });
  }
  // 2) Bölüme bağlı alanları (tarih, açıklama) kapsayıcı formdaki belirgin alanlarla çöz.
  for (const it of found) {
    if (it.field !== "date_start" && it.field !== "date_end" && it.field !== "description") continue;
    const box = sectionBox(it.el);
    const peers = box ? found.filter((x) => x !== it && box.contains(x.el)) : [];
    let sec: "exp" | "edu" | null = peers.some((x) => EXP_FIELDS.has(x.field)) ? "exp" : peers.some((x) => EDU_FIELDS.has(x.field)) ? "edu" : null;
    if (!sec && box) {
      const head = fold((box.getAttribute("aria-label") || "") + " " + cleanLabel(box.querySelector("h1,h2,h3,h4,legend") || box).slice(0, 200));
      sec = SECTION_CTX.edu.test(head) ? "edu" : SECTION_CTX.exp.test(head) ? "exp" : null;
    }
    if (it.field === "description") it.field = sec === "exp" ? "exp_description" : "description";
    else if (sec) it.field = ((sec === "exp" ? "exp_" : "edu_") + (it.field === "date_start" ? "start" : "end")) as ProfileField;
  }

  // 3) Yaz: alan başına ilk görünür eşleşme.
  const done = new Set<ProfileField>();
  for (const it of found) {
    if (done.has(it.field)) continue;
    done.add(it.field);
    if (it.field === "description" || it.field === "date_start" || it.field === "date_end") { skip(it.field, "bolum_belirsiz"); continue; }
    const guard = checkProfileTarget(it.el, it.label);
    if (guard) { skip(it.field, guard); continue; }
    const multi = it.el.tagName === "TEXTAREA";
    let v = valueFor(it.field, p, site, multi);
    if (!v) { skip(it.field, "paket_bos"); continue; }
    if (it.el.tagName === "SELECT") {
      const sel = it.el as HTMLSelectElement;
      const opts2 = Array.from(sel.options);
      const i = matchOption(opts2.map((o) => o.text), v);
      if (i < 0) { skip(it.field, "secenek_yok"); continue; }
      v = opts2[i].value;
    } else if (/_start$|_end$/.test(it.field)) {
      v = fitDate(it.el, v);
      if (!v) { skip(it.field, "bicim"); continue; }
    }
    const cur = (it.el.value || "").trim();
    if (cur && !opts.overwrite && !(it.el.tagName === "SELECT" && sel0(it.el as HTMLSelectElement))) {
      if (cur !== v.trim()) skip(it.field, "zaten_dolu");
      continue;
    }
    const max = (it.el as HTMLInputElement).maxLength;
    if (typeof max === "number" && max > 0 && v.length > max) v = v.slice(0, max);
    writeValue(it.el, v);
    result.filled.push({ field: it.field, label: it.label.slice(0, 80) });
    if (it.field === "skill" && !multi && p.skills.length > 1) skip("skill", "tek_tek_ekle");
  }
  // Pakette olup sayfada görünmeyen ana alanlar.
  const main: [ProfileField, boolean][] = [["headline", !!p.headline], ["about", !!p.about], ["skill", p.skills.length > 0]];
  for (const [f, has] of main) if (has && !done.has(f)) skip(f, "alan_yok");

  // 4) CV dosyası.
  const files = (deepAll(root, "input[type=file]") as HTMLInputElement[]).filter((x) => isRenderedLoose(x) && !x.disabled);
  const cvSpec = (opts.files || []).find((f) => f && f.kind === "cv");
  if (files.length) {
    const blob = (x: HTMLInputElement) => fold(labelsOf(x).join(" ") + " " + (x.getAttribute("accept") || ""));
    const input = files.find((x) => /\bcv\b|resume|ozgecmis|curriculum/.test(blob(x))) || (files.length === 1 ? files[0] : null);
    if (!input) skip("cv", "alan_yok");
    else if (!cvSpec) skip("cv", "cv_yok");
    else if (input.files && input.files.length && !opts.overwrite) skip("cv", "zaten_dolu");
    else {
      const file = specToFile(w, cvSpec);
      if (!file) skip("cv", "dosya_yazilamadi");
      else if (!acceptsFile(input.getAttribute("accept") || "", file)) skip("cv", "dosya_turu");
      else if (writeFiles(input, [file])) result.filled.push({ field: "cv", label: cvSpec.name });
      else skip("cv", "dosya_yazilamadi");
    }
  } else if (cvSpec) skip("cv", "alan_yok");
  return result;
}

/** Seçili seçenek boş yer tutucu mu ("Seçiniz"). */
function sel0(s: HTMLSelectElement): boolean {
  const o = s.options[s.selectedIndex];
  return !o || !o.value || /^(sec|select|choose|-)/.test(fold(o.text).trim());
}
