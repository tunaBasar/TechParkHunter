import { defineConfig } from "wxt";
import { KNOWN_MATCHES, DEFAULT_SERVER } from "./src/lib/domains";

// İzin gerekçeleri: README.md "İzinler".
export default defineConfig({
  modules: ["@wxt-dev/module-react"],
  srcDir: ".",
  outDir: process.env.TPH_E2E ? ".output-e2e" : ".output",
  manifest: ({ browser }) => ({
    name: "TechParkHunter",
    description: "İlanları gör, başvuru formlarını doldur. Gönder'e sen basarsın.",
    version: "1.5.1",
    permissions: ["storage", "scripting", "webNavigation", "notifications"],
    // TPH_E2E=1: yalnız uçtan uca test derlemesi (.output-e2e); izin penceresi otomasyonda açılamadığı için tüm siteler baştan verilir.
    host_permissions: [`${DEFAULT_SERVER}/*`, ...KNOWN_MATCHES, ...(process.env.TPH_E2E ? ["<all_urls>"] : [])],
    optional_host_permissions: ["<all_urls>"],
    action: { default_title: "TechParkHunter" },
    content_scripts: [{ matches: KNOWN_MATCHES, js: ["engine.js"], all_frames: true, run_at: "document_idle" }],
    ...(browser === "firefox"
      ? { browser_specific_settings: { gecko: { id: "techparkhunter@sslip.io", strict_min_version: "128.0" } } }
      : {}),
  }),
});
