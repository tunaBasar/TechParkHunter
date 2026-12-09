import { describe, expect, it } from "vitest";
import { parseEngineMsg, flattenProfile } from "../src/lib/protocol";
import { isKnownApplyUrl, matchesPattern, originPattern } from "../src/lib/domains";
import { eaReduce } from "../src/lib/easyApply";

describe("protocol", () => {
  it("validates engine messages", () => {
    expect(parseEngineMsg({ v: 1, type: "step", index: 1, final: true })).toMatchObject({ type: "step", final: true });
    expect(parseEngineMsg({ v: 1, type: "submit_observed", url: "u", evidence: "nope" })).toBeNull();
    expect(parseEngineMsg({ v: 1, type: "easy_apply_ready", snapshot_hash: "" })).toBeNull();
    expect(parseEngineMsg(JSON.stringify({ v: 1, type: "error", message: "x" }))).toEqual({ type: "error", message: "x" });
    expect(parseEngineMsg({ v: 1, type: "unknown" })).toBeNull();
  });
  it("flattens profile", () => {
    expect(flattenProfile({ values: { a: "1", n: 2, links: { github: "g" } } })).toEqual({ a: "1", n: "2", "links.github": "g" });
  });
});

describe("domains", () => {
  it("matches known apply hosts only", () => {
    expect(isKnownApplyUrl("https://boards.greenhouse.io/gitlab/jobs/1")).toBe(true);
    expect(isKnownApplyUrl("https://job-boards.eu.greenhouse.io/x")).toBe(true);
    expect(isKnownApplyUrl("https://acme.wd3.myworkdayjobs.com/en-US/x")).toBe(true);
    expect(isKnownApplyUrl("https://www.linkedin.com/jobs/view/1")).toBe(true);
    expect(isKnownApplyUrl("https://www.linkedin.com/feed/")).toBe(false);
    expect(isKnownApplyUrl("https://greenhouse.io.evil.com/")).toBe(false);
    expect(isKnownApplyUrl("http://jobs.lever.co/x")).toBe(false);
    expect(matchesPattern("https://*.kariyer.net/*", "https://kariyer.net/is-ilani/1")).toBe(true);
    expect(originPattern("http://127.0.0.1:8000/")).toBe("http://127.0.0.1/*");
  });
});

describe("easy apply state machine", () => {
  const ready = { t: "ready" as const, frameId: "0", hash: "h", summary: { steps: 1, fields_filled: 1 }, url: "u" };
  it("ready -> approving -> submitting -> done", () => {
    let s = eaReduce({ k: "idle" }, ready);
    s = eaReduce(s, { t: "approve" });
    expect(s.k).toBe("approving");
    s = eaReduce(s, { t: "approved", approvalId: "a", expiresAt: "e" });
    expect(s.k).toBe("submitting");
    expect(eaReduce(s, ready).k).toBe("submitting");
    expect(eaReduce(s, { t: "page_changed" }).k).toBe("submitting");
    expect(eaReduce(s, { t: "cancel" }).k).toBe("submitting");
    expect(eaReduce(s, { t: "result", ok: false, reason: "hash_mismatch" })).toMatchObject({ k: "done", ok: false });
  });
  it("invalidation and refusals", () => {
    expect(eaReduce(eaReduce({ k: "idle" }, ready), { t: "page_changed" }).k).toBe("invalid");
    const ap = eaReduce(eaReduce({ k: "idle" }, ready), { t: "approve" });
    expect(eaReduce(ap, { t: "approve_failed", status: 403 }).k).toBe("refused");
    expect(eaReduce(ap, { t: "page_changed" }).k).toBe("invalid");
    expect(eaReduce({ k: "idle" }, { t: "approve" }).k).toBe("idle");
  });
});
