// @vitest-environment node
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { canonicalJson, sha256 } from "../src/sha256";
// @ts-expect-error .mjs betiği
import { bundle, generatedSource, GENERATED } from "../scripts/build.mjs";

describe("sha256", () => {
  it.each(["", "abc", "ğüşİ€ 😀", "x".repeat(1000)])("node crypto ile aynı: %#", (s) => {
    expect(sha256(s)).toBe(createHash("sha256").update(s, "utf8").digest("hex"));
  });
  it("kanonik JSON anahtarları sıralar", () => {
    expect(canonicalJson({ b: 1, a: [{ d: 2, c: "x" }] })).toBe('{"a":[{"c":"x","d":2}],"b":1}');
  });
});

describe("paket", () => {
  it("engine.generated.ts güncel ve < 150 KB", async () => {
    const b = await bundle();
    expect(b.code.length).toBeLessThan(150 * 1024);
    expect(readFileSync(GENERATED, "utf8"), "cd engine && npm run build çalıştır").toBe(generatedSource(b));
  }, 30000);
});
