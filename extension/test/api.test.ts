import { beforeEach, describe, expect, it, vi } from "vitest";
import { call, downloadCv, getSession, setSession } from "../src/lib/api";
import { DEFAULT_SERVER, localServer } from "../src/lib/domains";

let stored: Record<string, unknown>;
const fetchMock = vi.fn();
beforeEach(() => {
  stored = {};
  vi.stubGlobal("chrome", { storage: { local: {
    get: vi.fn(async () => ({ tph_session: stored })),
    set: vi.fn(async (data) => { stored = data.tph_session; }),
  } } });
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(new Response("{}", { status: 200 }));
});

describe("yerel bağlantı", () => {
  it("varsayılan ve değişken port", () => {
    expect(localServer(DEFAULT_SERVER)).toBe("http://127.0.0.1:8765");
    expect(localServer("http://127.0.0.1:8766/")).toBe("http://127.0.0.1:8766");
  });
  it.each(["https://example.com", "http://localhost:8765", "https://127.0.0.1:8765", "http://127.0.0.1:8765/path", "http://user:pass@127.0.0.1:8765", "http://127.0.0.1:8765?x=1"])("uzak veya geçersiz adresi reddeder: %s", async (address) => {
    expect(() => localServer(address)).toThrow();
    await expect(setSession({ server: address })).rejects.toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it("eski uzak adresi ve giriş bilgilerini temizler", async () => {
    stored = { server: "https://old.example.com", token: "fake-old-token", email: "deniz@example.com" };
    expect(await getSession()).toEqual({ server: DEFAULT_SERVER });
    expect(stored).toEqual({ server: DEFAULT_SERVER });
    await call("GET", "/jobs/");
    expect(fetchMock.mock.calls[0][0]).toBe(`${DEFAULT_SERVER}/api/jobs/`);
    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty("Authorization");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ redirect: "error", credentials: "omit" });
  });
  it("doğrudan verilen uzak oturumu da engeller", async () => {
    expect((await call("GET", "/jobs/", undefined, { server: "https://old.example.com" })).ok).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it("CV yalnız aynı yerel kökenden indirilir", async () => {
    expect(await downloadCv("https://example.com/cv.pdf")).toBeNull();
    expect(await downloadCv("http://127.0.0.1:9999/cv.pdf")).toBeNull();
    expect(await downloadCv("//example.com/cv.pdf")).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    fetchMock.mockResolvedValue(new Response(new Uint8Array([1, 2, 3])));
    expect(await downloadCv("/api/packets/p1/cv.pdf")).toBe("AQID");
    expect(fetchMock.mock.calls[0]).toEqual([`${DEFAULT_SERVER}/api/packets/p1/cv.pdf`, { redirect: "error", credentials: "omit" }]);
  });
});
