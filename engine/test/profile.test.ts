import { describe, expect, it } from "vitest";
import { JSDOM } from "jsdom";
import { profileFill } from "../src/profile";
import { checkProfileTarget, clickNext, profileClick, UnsafeAction } from "../src/safe";
import { classifyButton, isProfileSave } from "../src/rules";
import { FILES, fixture, setup } from "./helpers";

// Sahte kişi: Deniz Yılmaz. Paketler sunucu sözleşmesi biçiminde (docs/agents/WORKER_RULES.md "Site profilleri").
const LI_PACK = {
  headline: "Backend geliştirici | Python, FastAPI",
  about: "Merhaba, ben Deniz. Örnek Yazılım'da servis geliştiriyorum.",
  experiences: [{ title: "Yazılım Mühendisi", company: "Örnek Yazılım A.Ş.", start: "2023-02", end: "", description: "API geliştirme." }],
  education: [{ school: "Örnek Üniversitesi", degree: "Lisans", field: "Bilgisayar Mühendisliği", start: "2019", end: "2023" }],
  skills: ["Python", "FastAPI", "PostgreSQL"],
};
const INDEED_PACK = { headline: "Yazılım Mühendisi", summary: "Python ve FastAPI ile 2 yıl deneyim.", skills: ["Python", "Docker"], experiences: [], education: [] };
const KN_PACK = {
  ozet: "Backend odaklı yazılım mühendisi.",
  deneyimler: [{ pozisyon: "Yazılım Mühendisi", firma: "Örnek Yazılım A.Ş.", baslangic: "2023-02", aciklama: "Servis geliştirme." }],
  egitim: [{ okul: "Örnek Üniversitesi", bolum: "Bilgisayar Mühendisliği", derece: "Lisans", bitis: "2023" }],
  yetenekler: ["Python", "FastAPI"],
  yabanci_diller: [{ dil: "İngilizce", seviye: "İleri" }],
};

const SAVE_WORDS = ["Kaydet", "Save", "Gönder", "Submit", "Paylaş", "Post", "Yayınla"];

function load(name: string) {
  const dom = new JSDOM(fixture(name), { url: "https://example.com/profile", pretendToBeVisual: true });
  const w = dom.window as any;
  // jsdom'da DataTransfer yok: helpers'taki taklidi kur.
  setupPolyfill(w);
  const events: string[] = [];
  w.document.addEventListener("click", (e: Event) => events.push("click:" + (e.target as Element).id), true);
  w.document.addEventListener("submit", (e: Event) => { events.push("submit"); e.preventDefault(); }, true);
  w.document.addEventListener("keydown", (e: KeyboardEvent) => events.push("key:" + e.key), true);
  const $ = (s: string) => w.document.querySelector(s) as any;
  return { w, doc: w.document as Document, $, events };
}

function setupPolyfill(w: any) {
  // helpers.setup ile aynı taklit; burada motorsuz ayrı JSDOM olduğu için yeniden.
  if (w.DataTransfer) return;
  w.DataTransfer = class {
    private list: File[] = [];
    items = { add: (f: File) => { this.list.push(f); } };
    get files() { const arr: any = [...this.list]; arr.item = (i: number) => arr[i]; Object.setPrototypeOf(arr, w.FileList.prototype); return arr; }
  };
  const desc = Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, "files")!;
  Object.defineProperty(w.HTMLInputElement.prototype, "files", {
    configurable: true, get() { return (this as any).__files ?? desc.get!.call(this); }, set(v) { (this as any).__files = v; },
  });
}

const fields = (r: { filled: { field: string }[] }) => r.filled.map((x) => x.field).sort();

describe("profileFill LinkedIn", () => {
  it("başlık, hakkında, beceri, açık deneyim formu ve CV; kaydet/paylaş yok", () => {
    const { doc, $, events } = load("profile_linkedin_synthetic.html");
    const r = profileFill(LI_PACK, "linkedin", { root: doc, files: FILES as any });
    expect(fields(r)).toEqual(["about", "cv", "exp_company", "exp_description", "exp_start", "exp_title", "headline", "skill"].sort());
    expect($("#single-line-text-form-component-headline").value).toBe(LI_PACK.headline);
    expect($("#about-ta").value).toBe(LI_PACK.about);
    expect($("#skill-in").value).toBe("Python");
    expect($("#t").value).toBe("Yazılım Mühendisi");
    expect($("#sd").value).toBe("2023-02");
    expect($("#cvf").files[0].name).toBe("Deniz_Yilmaz_CV.pdf");
    expect($("#fn").value).toBe("Deniz");
    expect($("#pw").value).toBe("");
    expect($("#share").checked).toBe(false);
    // Kapalı eğitim formu doldurulmaz, yeni kayıt açılmaz.
    expect($("#sc").value).toBe("");
    expect(r.skipped).toContainEqual({ field: "skill", reason: "tek_tek_ekle" });
    expect(events.filter((e) => e.startsWith("click") || e === "submit" || e.startsWith("key"))).toEqual([]);
  });
  it("sınırlar: başlık 220", () => {
    const { doc, $ } = load("profile_linkedin_synthetic.html");
    profileFill({ ...LI_PACK, headline: "x".repeat(400) }, "linkedin", { root: doc });
    expect($("#single-line-text-form-component-headline").value.length).toBe(220);
  });
  it("CV yoksa neden döner", () => {
    const { doc } = load("profile_linkedin_synthetic.html");
    const r = profileFill(LI_PACK, "linkedin", { root: doc, files: [] });
    expect(r.skipped).toContainEqual({ field: "cv", reason: "cv_yok" });
  });
});

describe("profileFill Indeed", () => {
  it("başlık, özet, beceri, CV; TC ve pazarlama dokunulmaz", () => {
    const { doc, $, events } = load("profile_indeed_synthetic.html");
    const r = profileFill(INDEED_PACK, "indeed", { root: doc, files: FILES as any });
    expect(fields(r)).toEqual(["about", "cv", "headline", "skill"]);
    expect($("#summary").value).toBe(INDEED_PACK.summary);
    expect($("#skills").value).toBe("Python");
    expect($("#tc").value).toBe("");
    expect($("#mk").checked).toBe(false);
    expect($("#rf").files[0].name).toBe("Deniz_Yilmaz_CV.pdf");
    expect(events).toEqual([]);
  });
  it("dolu alanın üstüne yazmaz", () => {
    const { doc, $ } = load("profile_indeed_synthetic.html");
    $("#headline").value = "Kullanıcının kendi başlığı";
    const r = profileFill(INDEED_PACK, "indeed", { root: doc });
    expect($("#headline").value).toBe("Kullanıcının kendi başlığı");
    expect(r.skipped).toContainEqual({ field: "headline", reason: "zaten_dolu" });
  });
});

describe("profileFill Kariyer.net", () => {
  it("özet, deneyim, eğitim, yetenek, dil, CV", () => {
    const { doc, $, events } = load("profile_kariyernet_synthetic.html");
    const r = profileFill(KN_PACK, "kariyernet", { root: doc, files: FILES as any });
    expect($("textarea[name=ozet]").value).toBe(KN_PACK.ozet);
    expect($("#poz").value).toBe("Yazılım Mühendisi");
    expect($("#firma").value).toBe("Eski Firma");
    expect(r.skipped).toContainEqual({ field: "exp_company", reason: "zaten_dolu" });
    expect($("#bas").value).toBe("2023-02");
    expect($("#tanim").value).toBe("Servis geliştirme.");
    expect($("#okul").value).toBe("Örnek Üniversitesi");
    expect($("#bolum").value).toBe("Bilgisayar Mühendisliği");
    expect($("#derece").value).toBe("2");
    expect($("#eb").value).toBe("2023");
    expect($("#yet").value).toBe("Python, FastAPI");
    expect($("#dil").value).toBe("İngilizce (İleri)");
    expect($("#cv").files[0].name).toBe("Deniz_Yilmaz_CV.pdf");
    expect(events).toEqual([]);
  });
  it("paket boşsa uydurmaz", () => {
    const { doc, $ } = load("profile_kariyernet_synthetic.html");
    const r = profileFill({}, "kariyernet", { root: doc });
    expect(r.filled).toEqual([]);
    expect($("#poz").value).toBe("");
    expect(r.skipped).toContainEqual({ field: "about", reason: "paket_bos" });
  });
  it("bilinmeyen site", () => {
    const { doc } = load("profile_kariyernet_synthetic.html");
    expect(profileFill(KN_PACK, "x" as any, { root: doc }).skipped).toEqual([{ field: "*", reason: "bilinmeyen_site" }]);
  });
});

describe("profil modunda safe.ts kaydet/gönder kapısı", () => {
  const dom = new JSDOM(`<form>${SAVE_WORDS.map((w, i) => `<button id="b${i}" type="button">${w}</button>`).join("")}
    <input type="submit" id="is" value="Kaydet"><input id="pw" type="password"><input id="tc" name="tcKimlikNo">
    <input type="checkbox" id="cb"><input id="ok" aria-label="Headline"></form>`);
  const d = dom.window.document;
  const clicks: string[] = [];
  d.addEventListener("click", (e) => clicks.push((e.target as Element).id), true);
  it.each(SAVE_WORDS.map((w, i) => [w, i] as const))("%s: kaydet kelimesi, yazılmaz, basılmaz", (word, i) => {
    const el = d.getElementById("b" + i) as HTMLElement;
    expect(isProfileSave(word)).toBe(true);
    expect(checkProfileTarget(el)).toBe("button");
    expect(() => profileClick(el)).toThrow(UnsafeAction);
    expect(() => profileClick(el)).toThrow(/kaydet\/gönder/);
    expect(() => clickNext(el, { stepped: true, current: 1, total: 3 })).toThrow(UnsafeAction);
    expect(clicks).toEqual([]);
  });
  it("gönderim kelimeleri profil kaydet listesinde de", () => {
    for (const w of ["Submit", "Gönder"]) expect(classifyButton(w)).toBe("submit");
  });
  it("submit girişi, şifre, TC ve onay kutusu reddedilir; metin alanı serbest", () => {
    expect(checkProfileTarget(d.getElementById("is")!)).toBe("button");
    expect(checkProfileTarget(d.getElementById("pw")!)).toBe("sensitive");
    expect(checkProfileTarget(d.getElementById("tc")!)).toBe("sensitive");
    expect(checkProfileTarget(d.getElementById("cb")!)).toBe("choice");
    expect(checkProfileTarget(d.getElementById("ok")!)).toBeNull();
    expect(clicks).toEqual([]);
  });
});

describe("motor mesajı profile_fill", () => {
  it("profile_result döner, tıklama yok", () => {
    const { t, $, doc } = setup(fixture("profile_indeed_synthetic.html"), "https://tr.indeed.com/profile");
    const ev: string[] = [];
    doc.addEventListener("click", () => ev.push("click"), true);
    doc.addEventListener("submit", (e) => { ev.push("submit"); e.preventDefault(); }, true);
    t.deliver({ type: "profile_fill", site: "indeed", pack: INDEED_PACK, files: FILES });
    const r = t.last("profile_result");
    expect(r.site).toBe("indeed");
    expect(r.filled.map((x: any) => x.field).sort()).toEqual(["about", "cv", "headline", "skill"]);
    expect(Array.isArray(r.skipped)).toBe(true);
    expect($("#headline").value).toBe("Yazılım Mühendisi");
    expect(ev).toEqual([]);
  });
});
