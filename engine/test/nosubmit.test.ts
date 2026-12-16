import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { classifyButton } from "../src/rules";
import { buttonText } from "../src/dom";
import { drain, fillMsg, fixture, setup } from "./helpers";

const NAMES = readdirSync(resolve(__dirname, "../fixtures")).filter((f) => f.endsWith(".html") && !f.startsWith("iframe_"));

describe("motor hiçbir yolda gönder/kaydet düğmesine basmaz (istisna yok)", () => {
  it.each(NAMES)("%s: gönder tıklaması ve form gönderimi yok", async (name) => {
    for (const url of ["https://www.linkedin.com/jobs/view/1/"]) {
      const ctx = setup(fixture(name), url);
      const clicked: string[] = [];
      let submits = 0;
      ctx.doc.addEventListener("click", (e) => {
        const b = (e.target as Element).closest?.("button, input[type=submit], [role=button], a") as HTMLElement | null;
        if (b && classifyButton(buttonText(b)) === "submit") clicked.push(buttonText(b));
      }, true);
      ctx.doc.addEventListener("submit", () => { submits++; }, true);
      ctx.t.deliver(fillMsg());
      await drain(ctx.e);
      // Eski istisna mesajları artık yok sayılır: hiçbir tıklama doğurmaz.
      for (const type of ["easy_apply_submit", "batch_submit", "profile_fill"]) {
        ctx.t.deliver({ type, approval_id: "a", snapshot_hash: "h", expires_at: Date.now() + 60000, batch_id: "b", job_id: 1, token: "t" });
      }
      await drain(ctx.e);
      expect(clicked).toEqual([]);
      expect(submits).toBe(0);
      expect(ctx.t.sent.some((m) => /result$/.test(m.type) && /easy_apply|batch|profile/.test(m.type))).toBe(false);
    }
  }, 120000);
});
