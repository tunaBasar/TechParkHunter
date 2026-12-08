import { build } from "esbuild";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
export const GENERATED = resolve(root, "../mobile/src/features/browser/engine.generated.ts");

export async function bundle() {
  const r = await build({
    entryPoints: [resolve(root, "src/index.ts")], bundle: true, format: "iife", minify: true,
    target: ["chrome69"], write: false, legalComments: "none", define: { __ENGINE_BUILD__: '"__BUILD__"' },
  });
  let code = r.outputFiles[0].text;
  const version = createHash("sha256").update(code).digest("hex").slice(0, 16);
  code = code.replace("__BUILD__", version);
  return { code, version };
}

export function generatedSource({ code, version }) {
  return `// OTOMATİK ÜRETİLDİ: cd engine && npm run build. Elle düzenleme.\n` +
    `export const ENGINE_VERSION: string = ${JSON.stringify(version)};\n` +
    `export const ENGINE_SOURCE: string = ${JSON.stringify(code)};\n`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const b = await bundle();
  mkdirSync(resolve(root, "dist"), { recursive: true });
  writeFileSync(resolve(root, "dist/engine.js"), b.code);
  if (process.env.TPH_NO_GENERATED) console.log("TPH_NO_GENERATED: generated dosya yazılmadı");
  else { mkdirSync(dirname(GENERATED), { recursive: true }); writeFileSync(GENERATED, generatedSource(b)); }
  console.log(`engine ${b.version}: ${(b.code.length / 1024).toFixed(1)} KB -> dist/engine.js` + (process.env.TPH_NO_GENERATED ? "" : `, ${GENERATED}`));
  void readFileSync;
}
