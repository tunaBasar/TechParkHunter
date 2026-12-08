import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { Engine } from "../src/engine";
import { MemoryTransport } from "../src/transport";

export const PROFILE = {
  first_name: "Deniz", middle_name: "", last_name: "Yılmaz", email: "deniz.yilmaz@example.com",
  phone: "+90 555 000 00 00", city: "İstanbul", country: "Türkiye", postal_code: "34000",
  linkedin: "https://www.linkedin.com/in/deniz-yilmaz-ornek", github: "https://github.com/deniz-ornek",
  portfolio: "https://deniz.example.com", current_company: "Örnek Yazılım A.Ş.", headline: "Yazılım Mühendisi",
  university: "Örnek Üniversitesi", degree: "Bilgisayar Mühendisliği", graduation_year: "2024", address: "Örnek Mah. 1",
};
export const PDF_B64 = Buffer.from("%PDF-1.4\n% sahte\n%%EOF\n").toString("base64");
export const FILES = [
  { kind: "cv", name: "Deniz_Yilmaz_CV.pdf", mime: "application/pdf", base64: PDF_B64 },
  { kind: "cover_letter", name: "Deniz_Yilmaz_On_Yazi.pdf", mime: "application/pdf", base64: PDF_B64 },
];
export function fillMsg(over: Record<string, unknown> = {}) {
  return {
    type: "fill", profile: PROFILE,
    packet: { lang: "en", cover_letter: "Merhaba, bu pozisyona ilgiyle başvuruyorum.", answers: [] },
    files: FILES, saved_answers: [], options: { easy_apply: false }, ...over,
  };
}

/** jsdom'da DataTransfer yok: küçük bir taklit. */
function polyfill(w: any) {
  if (w.DataTransfer) return;
  w.DataTransfer = class {
    private list: File[] = [];
    items = { add: (f: File) => { this.list.push(f); } };
    get files() {
      const arr: any = [...this.list];
      arr.item = (i: number) => arr[i];
      Object.setPrototypeOf(arr, w.FileList.prototype);
      return arr;
    }
  };
  const desc = Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, "files")!;
  Object.defineProperty(w.HTMLInputElement.prototype, "files", {
    configurable: true, get() { return (this as any).__files ?? desc.get!.call(this); },
    set(v) { (this as any).__files = v; },
  });
}

export function fixture(name: string): string {
  return readFileSync(resolve(__dirname, "../fixtures", name), "utf8");
}

export function setup(html: string, url = "https://example.com/apply", scripts = false) {
  const dom = new JSDOM(html, { url, pretendToBeVisual: true, runScripts: scripts ? "dangerously" : undefined });
  const w = dom.window as any;
  polyfill(w);
  const t = new MemoryTransport();
  const e = new Engine(w, t, { helloThrottleMs: 0, debounceMs: 0 });
  e.start();
  const $ = (s: string) => w.document.querySelector(s) as any;
  return { dom, w, t, e, $, doc: w.document as Document };
}

export const tick = (ms = 5) => new Promise((r) => setTimeout(r, ms));
/** Motor adım değiştirip yeniden doldurana kadar bekler. */
export async function settle(n = 12) { for (let i = 0; i < n; i++) await tick(5); }

/** Açılır liste işleri (zincirlenebilir) bitene kadar bekler. */
export async function drain(e: { idle: Promise<void> }) {
  for (let i = 0; i < 20; i++) { const p = e.idle; await p; await tick(40); if (p === e.idle) return; }
}
