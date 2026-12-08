import { describe, expect, it } from "vitest";
import { fillMsg, fixture, settle, setup } from "./helpers";

const ANSWERS = [
  { question: "How many years of work experience do you have with Python?", value: "3" },
  { question: "Are you legally authorized to work in Turkey?", value: "Yes" },
];
const later = () => new Date(Date.now() + 120000).toISOString();

async function ready(fx = "linkedin_easyapply_desktop.html", easy = true) {
  const c = setup(fixture(fx), "https://www.linkedin.com/jobs/view/4000000001/", true);
  c.t.deliver(fillMsg({ saved_answers: ANSWERS, options: { easy_apply: easy } }));
  await settle(40);
  return c;
}

describe("LinkedIn Easy Apply", () => {
  it("mod açıkken bütün adımları doldurur, son adımda durur, ready yollar", async () => {
    const c = await ready();
    expect(c.w.__step).toBe(4);
    expect(c.w.__submitted).toBeUndefined();
    const r = c.t.of("easy_apply_ready");
    expect(r).toHaveLength(1);
    expect(r[0].snapshot_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(r[0].summary).toMatchObject({ steps: 4, title: "Software Engineer", company: "Örnek Teknoloji", cv_file: "Deniz_Yilmaz_CV.pdf" });
    expect((c.doc.querySelector("#ea-years") as HTMLInputElement).value).toBe("3");
    expect(c.t.last("step")).toMatchObject({ index: 4, final: true });
  });

  it("mod kapalıyken ilerlemez ve hiç ready yok", async () => {
    const c = await ready(undefined, false);
    expect(c.w.__step).toBe(1);
    expect((c.doc.querySelector("#ea-fn") as HTMLInputElement).value).toBe("Deniz");
    expect(c.t.of("easy_apply_ready")).toHaveLength(0);
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a1", snapshot_hash: "x".repeat(64), expires_at: later() });
    expect(c.t.last("easy_apply_result")).toMatchObject({ ok: false, reason: "mode_off" });
    expect(c.w.__submitted).toBeUndefined();
  });

  it("doğru onayla tek kez gönderir; ikinci istek reddedilir", async () => {
    const c = await ready();
    const h = c.t.last("easy_apply_ready").snapshot_hash;
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a1", snapshot_hash: h, expires_at: later() });
    expect(c.t.last("easy_apply_result")).toEqual({ v: 1, type: "easy_apply_result", ok: true });
    expect(c.w.__submitted).toBe(1);
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a1", snapshot_hash: h, expires_at: later() });
    expect(c.t.last("easy_apply_result")).toMatchObject({ ok: false, reason: "already_used" });
    expect(c.w.__submitted).toBe(1);
  });

  it("yanlış hash, süresi geçmiş onay reddedilir", async () => {
    const c = await ready();
    const h = c.t.last("easy_apply_ready").snapshot_hash;
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a", snapshot_hash: "0".repeat(64), expires_at: later() });
    expect(c.t.last("easy_apply_result").reason).toBe("hash_mismatch");
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a", snapshot_hash: h, expires_at: new Date(Date.now() - 1000).toISOString() });
    expect(c.t.last("easy_apply_result").reason).toBe("expired");
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a", snapshot_hash: h, expires_at: Math.floor(Date.now() / 1000) - 5 });
    expect(c.t.last("easy_apply_result").reason).toBe("expired");
    expect(c.w.__submitted).toBeUndefined();
  });

  it("ready sonrası input/change geçersiz kılar (invalidated bir kez)", async () => {
    const c = await ready();
    const h = c.t.last("easy_apply_ready").snapshot_hash;
    const cb = c.doc.querySelector("#follow-company-checkbox") as HTMLInputElement;
    cb.checked = false;
    cb.dispatchEvent(new c.w.Event("change", { bubbles: true }));
    cb.dispatchEvent(new c.w.Event("input", { bubbles: true }));
    expect(c.t.of("easy_apply_invalidated")).toEqual([{ v: 1, type: "easy_apply_invalidated", reason: "changed" }]);
    c.t.deliver({ type: "easy_apply_submit", approval_id: "a", snapshot_hash: h, expires_at: later() });
    expect(c.t.last("easy_apply_result")).toMatchObject({ ok: false, reason: "changed" });
    expect(c.w.__submitted).toBeUndefined();
  });

  it("hash: önceki adım değerleri + URL kapsanır (aynı içerik aynı hash)", async () => {
    const a = await ready();
    const b = await ready();
    expect(a.t.last("easy_apply_ready").snapshot_hash).toBe(b.t.last("easy_apply_ready").snapshot_hash);
    const c = setup(fixture("linkedin_easyapply_desktop.html"), "https://www.linkedin.com/jobs/view/4000000001/", true);
    c.t.deliver(fillMsg({ saved_answers: [{ ...ANSWERS[0], value: "4" }, ANSWERS[1]], options: { easy_apply: true } }));
    await settle(40);
    expect(c.t.last("easy_apply_ready").snapshot_hash).not.toBe(a.t.last("easy_apply_ready").snapshot_hash);
  });

  it("mobil web düzeni (modal yok, tam sayfa form) tanınır", async () => {
    const c = setup(fixture("linkedin_easyapply_mobile.html"), "https://www.linkedin.com/jobs/view/4000000002/apply/", true);
    c.t.deliver(fillMsg({ options: { easy_apply: true } }));
    await settle(40);
    expect(c.t.last("hello").ats).toBe("linkedin");
    expect(c.w.__step).toBe(3);
    expect((c.doc.querySelector("#m-phone") as HTMLInputElement).value).toBe("+90 555 000 00 00");
    expect(c.t.of("easy_apply_ready")).toHaveLength(1);
    expect(c.t.last("easy_apply_ready").summary).toMatchObject({ title: "Backend Developer", company: "Örnek Yazılım", steps: 3 });
    expect(c.w.__submitted).toBeUndefined();
  });
});
