import { describe, expect, it, vi } from "vitest";
import { markIfServerPage, shouldMark, serverOrigin, type MarkerDeps } from "../src/lib/marker";

const mk = (server: string | null, perm = true): MarkerDeps & { set: ReturnType<typeof vi.fn> } => {
  const set = vi.fn(async () => {});
  return { getServer: async () => server, hasOrigin: async () => perm, setMarker: set, version: "1.5.1", set };
};

describe("kurulu işareti", () => {
  it("eski uzak kökende işaret koymaz", async () => {
    const d = mk("https://old.example.com");
    expect(await markIfServerPage(d, 1, 0, "https://old.example.com/")).toBe(false);
    expect(d.set).not.toHaveBeenCalled();
  });
  it("doğru kökende işaret koyar", async () => {
    const d = mk("http://127.0.0.1:8765/");
    expect(await markIfServerPage(d, 5, 0, "http://127.0.0.1:8765/jobs?x=1")).toBe(true);
    expect(d.set).toHaveBeenCalledWith(5, "1.5.1");
  });
  it("başka kökende koymaz", async () => {
    const d = mk("http://127.0.0.1:8765");
    for (const u of ["https://evil.example.com/", "http://srv.example.com/", "http://127.0.0.1:8765:8443/", "http://127.0.0.1:8765.evil.io/"])
      expect(await markIfServerPage(d, 1, 0, u)).toBe(false);
    expect(d.set).not.toHaveBeenCalled();
  });
  it("sunucu ayarlı değilse hiçbir şey yapmaz", async () => {
    for (const s of [null, "", "  ", "not a url"]) {
      const d = mk(s);
      expect(await markIfServerPage(d, 1, 0, "http://127.0.0.1:8765/")).toBe(false);
      expect(d.set).not.toHaveBeenCalled();
    }
    expect(serverOrigin(undefined)).toBeNull();
  });
  it("izin yoksa ya da alt çerçevedeyse koymaz", async () => {
    const d = mk("http://127.0.0.1:8765", false);
    expect(await markIfServerPage(d, 1, 0, "http://127.0.0.1:8765/")).toBe(false);
    const e = mk("http://127.0.0.1:8765");
    expect(await markIfServerPage(e, 1, 3, "http://127.0.0.1:8765/")).toBe(false);
    expect(shouldMark("http://127.0.0.1:8765", "http://127.0.0.1:8765/a")).toBe(true);
  });
});
