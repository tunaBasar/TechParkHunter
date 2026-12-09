// Motoru engine/ paketinden tek IIFE olarak derler: public/engine.js (Port taşıyıcısı + motor).
import { build } from "esbuild";
import { createHash } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const r = await build({
  entryPoints: [resolve(root, "../engine/src/transports/extension-entry.ts")], bundle: true, format: "iife",
  minify: true, target: ["chrome110", "firefox115"], write: false, legalComments: "none",
  define: { __ENGINE_BUILD__: '"__BUILD__"' },
});
let code = r.outputFiles[0].text;
const version = createHash("sha256").update(code).digest("hex").slice(0, 16);
code = code.replace("__BUILD__", version);
mkdirSync(resolve(root, "public"), { recursive: true });
writeFileSync(resolve(root, "public/engine.js"), code);
console.log(`engine ${version}: ${(code.length / 1024).toFixed(1)} KB -> public/engine.js`);
