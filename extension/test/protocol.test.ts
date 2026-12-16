import { describe, expect, it } from "vitest";
import { parseEngineMsg, flattenProfile } from "../src/lib/protocol";
import { isKnownApplyUrl, matchesPattern, originPattern } from "../src/lib/domains";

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
