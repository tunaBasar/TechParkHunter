import { describe, expect, it, vi } from "vitest";
import { markIfServerPage, shouldMark, serverOrigin, type MarkerDeps } from "../src/lib/marker";

const mk = (server: string | null, perm = true): MarkerDeps & { set: ReturnType<typeof vi.fn> } => {
  const set = vi.fn(async () => {});
  return { getServer: async () => server, hasOrigin: async () => perm, setMarker: set, version: "1.5.1", set };
};

describe("kurulu işareti", () => {
  it("doğru kökende işaret koyar", async () => {
    const d = mk("https://srv.example.com/");
    expect(await markIfServerPage(d, 5, 0, "https://srv.example.com/jobs?x=1")).toBe(true);
    expect(d.set).toHaveBeenCalledWith(5, "1.5.1");
  });
  it("başka kökende koymaz", async () => {
    const d = mk("https://srv.example.com");
    for (const u of ["https://evil.example.com/", "http://srv.example.com/", "https://srv.example.com:8443/", "https://srv.example.com.evil.io/"])
      expect(await markIfServerPage(d, 1, 0, u)).toBe(false);
    expect(d.set).not.toHaveBeenCalled();
  });
  it("sunucu ayarlı değilse hiçbir şey yapmaz", async () => {
    for (const s of [null, "", "  ", "not a url"]) {
      const d = mk(s);
      expect(await markIfServerPage(d, 1, 0, "https://srv.example.com/")).toBe(false);
      expect(d.set).not.toHaveBeenCalled();
    }
    expect(serverOrigin(undefined)).toBeNull();
  });
  it("izin yoksa ya da alt çerçevedeyse koymaz", async () => {
    const d = mk("https://srv.example.com", false);
    expect(await markIfServerPage(d, 1, 0, "https://srv.example.com/")).toBe(false);
    const e = mk("https://srv.example.com");
    expect(await markIfServerPage(e, 1, 3, "https://srv.example.com/")).toBe(false);
    expect(shouldMark("https://srv.example.com", "https://srv.example.com/a")).toBe(true);
  });
});
