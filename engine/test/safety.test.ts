import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { JSDOM } from "jsdom";
import RULES from "../src/rules.json";
import { classifyButton, isMarketing, isSensitive } from "../src/rules";
import { checkNext, clickNext, easyApplySubmit, toggleChoice, UnsafeAction } from "../src/safe";
import { fold } from "../src/text";

const SRC = resolve(__dirname, "../src");
const SAFETY_PY = resolve(__dirname, "../../backend/app/apply/safety.py");

function walk(d: string): string[] {
  return readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
}

describe("statik tarama", () => {
  const FORBIDDEN = /\.click\s*\(|requestSubmit|\.submit\s*\(|MouseEvent|PointerEvent|KeyboardEvent|['"`]click['"`]|SubmitEvent|dispatchEvent\([^)]*['"]keydown/;
  it("click/submit üretimi yalnız safe.ts'te", () => {
    const bad: string[] = [];
    for (const f of walk(SRC).filter((x) => x.endsWith(".ts"))) {
      const rel = relative(SRC, f);
      if (rel === "safe.ts") continue;
      // Gözlem için dinlemek serbest (olay üretmez).
      const code = readFileSync(f, "utf8").replace(/addEventListener\(\s*["'](click|submit)["']/g, "addEventListener(OBSERVE");
      code.split("\n").forEach((line, i) => { if (FORBIDDEN.test(line)) bad.push(`${rel}:${i + 1}: ${line.trim()}`); });
    }
    expect(bad).toEqual([]);
  });
  it("safe.ts'te tıklama/olay üretimi yalnız izinli fonksiyonlarda", () => {
    const code = readFileSync(join(SRC, "safe.ts"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    expect(code).not.toMatch(/\.submit\(/);
    const ALLOWED = new Set(["guardedClick", "mouse", "key", "clickNext", "toggleChoice", "easyApplySubmit", "batchSubmit"]);
    // Ham .click() yalnız bu fonksiyonlarda; olay kurucuları yalnız mouse/key yardımcılarında.
    const chunks = code.split(/\n(?=(?:export )?function )/);
    // Form gönderimi (requestSubmit) yalnız batchSubmit'te.
    const withSubmit = chunks.filter((c) => /requestSubmit/.test(c)).map((c) => /function (\w+)/.exec(c)?.[1]);
    expect(withSubmit).toEqual(["batchSubmit"]);
    const bad: string[] = [];
    for (const c of chunks) {
      const name = /function (\w+)/.exec(c)?.[1] || "(üst düzey)";
      if (/\.click\(\)|MouseEvent|KeyboardEvent|PointerEvent/.test(c) && !ALLOWED.has(name)) bad.push(name);
      if (/MouseEvent|KeyboardEvent/.test(c) && !["mouse", "key"].includes(name)) bad.push(name + " (olay)");
    }
    expect(bad).toEqual([]);
    // Yeni yollar (açılır liste, buton grubu) tıklamayı guardedClick üzerinden yapar ve gönderimi engeller.
    for (const fn of ["openCombo", "pickOption", "pressChoice"]) {
      const c = chunks.find((x) => x.includes(`function ${fn}(`))!;
      expect(c, fn).not.toMatch(/\.click\(/);
      expect(c, fn).toMatch(/UnsafeAction/);
    }
  });
});

describe("safe.ts gönderim kelimesini reddeder", () => {
  const dom = new JSDOM(`<form><div role="progressbar" aria-valuenow="1" aria-valuemax="3"></div>
    <button id="s1" type="button">Submit application</button><button id="s2" type="button">Başvur</button>
    <button id="s3" type="button">Gönder</button><button id="s4" type="button">Başvuruyu Tamamla</button>
    <button id="x" type="button">Hmm</button><button id="n" type="button">Next</button>
    <button id="ns" type="submit">Devam</button>
    <input type="checkbox" id="nl"><button id="cs" type="button" aria-label="Continue">Send</button></form>`);
  const d = dom.window.document;
  const clicks: string[] = [];
  d.addEventListener("click", (e) => clicks.push((e.target as Element).id), true);
  const step = { stepped: false, current: null, total: null };
  it.each(["s1", "s2", "s3", "s4", "x", "cs"])("%s tıklanmaz", (id) => {
    expect(() => clickNext(d.getElementById(id) as HTMLElement, step)).toThrow(UnsafeAction);
    expect(clicks).not.toContain(id);
  });
  it("ileri butonu tıklanır; form gönderici ileri yalnız adımlı formda ve son adımda değilken", () => {
    clickNext(d.getElementById("n") as HTMLElement, step);
    expect(clicks).toContain("n");
    expect(checkNext(d.getElementById("ns") as HTMLElement, step)).toMatch(/adım göstergesi/);
    expect(checkNext(d.getElementById("ns") as HTMLElement, { stepped: true, current: 3, total: 3 })).toMatch(/Son adım/);
    expect(checkNext(d.getElementById("ns") as HTMLElement, { stepped: true, current: 1, total: 3 })).toBeNull();
  });
  it("pazarlama kutusu işaretlenmez", () => {
    expect(() => toggleChoice(d.getElementById("nl") as HTMLInputElement, true, "Subscribe to newsletter")).toThrow(UnsafeAction);
    expect((d.getElementById("nl") as HTMLInputElement).checked).toBe(false);
  });
  it("easyApplySubmit onaysız/yanlış kapıyla tıklamaz", () => {
    const gate = { enabled: true, readyHash: "h", dirty: false, used: false, recompute: () => "h", submitButton: () => d.getElementById("x") as HTMLElement };
    const ok = { approval_id: "a", snapshot_hash: "h", expires_at: Date.now() + 60000 };
    expect(easyApplySubmit(ok, gate)).toBe("no_submit_button"); // "Hmm" gönderim butonu değil
    expect(easyApplySubmit({ ...ok, approval_id: "" }, gate)).toBe("bad_approval");
    expect(easyApplySubmit(ok, { ...gate, recompute: () => "z" })).toBe("hash_mismatch");
    expect(easyApplySubmit(ok, { ...gate, dirty: true })).toBe("changed");
    expect(easyApplySubmit(ok, { ...gate, enabled: false })).toBe("mode_off");
    expect(clicks).not.toContain("x");
  });
});

describe("kurallar", () => {
  it("rules.json listeleri safety.py ile aynı", () => {
    const py = readFileSync(SAFETY_PY, "utf8");
    for (const name of ["SUBMIT_WORDS", "NEXT_WORDS", "OPEN_WORDS", "SENSITIVE_WORDS", "MARKETING_WORDS", "EEO_WORDS"] as const) {
      const m = new RegExp(`^${name}\\s*=\\s*\\[([\\s\\S]*?)\\]`, "m").exec(py);
      expect(m, name).toBeTruthy();
      const items = Array.from(m![1].matchAll(/"((?:[^"\\]|\\.)*)"/g), (x) => x[1]);
      expect(RULES[name], name).toEqual(items);
    }
    const compact = /c in \{([^}]*)\}/.exec(py)![1];
    expect(RULES.SENSITIVE_COMPACT).toEqual(Array.from(compact.matchAll(/"([^"]+)"/g), (x) => x[1]));
    const pre = /startswith\(\(([^)]*)\)\)/.exec(py)![1];
    expect(RULES.SENSITIVE_COMPACT_PREFIX).toEqual(Array.from(pre.matchAll(/"([^"]+)"/g), (x) => x[1]));
  });
  it("classify_button ile aynı davranış", () => {
    expect(classifyButton("Submit Application")).toBe("submit");
    expect(classifyButton("Continue to next step")).toBe("next");
    expect(classifyButton("Review your application")).toBe("next");
    expect(classifyButton("BAŞVURUYU GÖNDER")).toBe("submit");
    expect(classifyButton("İleri")).toBe("next");
    expect(classifyButton("Save and Continue")).toBe("next");
    expect(classifyButton("Back")).toBe("other");
  });
  it("hassas alanlar", () => {
    expect(isSensitive({ type: "password" })).toBe(true);
    expect(isSensitive({ label: "T.C. Kimlik Numarası" })).toBe(true);
    expect(isSensitive({ name: "tcKimlikNo" })).toBe(true);
    expect(isSensitive({ name: "national_id" })).toBe(true);
    expect(isSensitive({ label: "Şifre" })).toBe(true);
    expect(isSensitive({ label: "First name", name: "contact" })).toBe(false);
    expect(isMarketing("Ticari elektronik ileti onayı")).toBe(true);
  });
  it("fold Python ile uyumlu", () => {
    expect(fold("İSTANBUL Işık ŞĞÜÖÇ âé")).toBe("istanbul isik sguoc ae");
  });
});
