// Sentetik fixture'ları üretir (React uygulaması tek satır içi betik olarak gömülür).
import { build } from "esbuild";
import { writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const r = await build({
  entryPoints: [resolve(root, "fixtures-src/react_app.tsx")], bundle: true, minify: true, write: false, format: "iife",
  define: { "process.env.NODE_ENV": '"production"' }, target: ["chrome90"], jsx: "automatic", legalComments: "none",
});
const js = r.outputFiles[0].text.replace(/<\/script/gi, "<\\/script");
writeFileSync(resolve(root, "fixtures/react_select_synthetic.html"), `<!doctype html>
<!-- tph-fixture: synthetic=yes. Gerçek react-select (Greenhouse'un yeni sorularıyla aynı kütüphane ve classNamePrefix "select"), React ARIA combobox/listbox ve Ashby tarzı evet/hayır butonları. Kaynak: engine/fixtures-src/react_app.tsx (node scripts/make-fixtures.mjs). -->
<html lang="en"><head><meta charset="utf-8"><title>Apply | Örnek</title></head>
<body><div id="root"></div><script>${js}</script></body></html>
`);
console.log("react_select_synthetic.html", js.length);
