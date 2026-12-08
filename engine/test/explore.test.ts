import { readdirSync } from "node:fs";
import { it } from "vitest";
import { fillMsg, fixture, setup } from "./helpers";
it.skipIf(!process.env.EXPLORE)("explore", () => {
  for (const f of readdirSync(__dirname + "/../fixtures").filter((x) => x.endsWith(".html") && x.includes(process.env.EXPLORE!))) {
    const { t } = setup(fixture(f), "http://localhost/x");
    t.deliver(fillMsg());
    const h = t.of("hello").filter((m) => m.form).pop();
    const r = t.last("fill_result");
    console.log("=== " + f, "ats=", h?.ats);
    console.log("fields:", h?.form?.fields.map((x: any) => `${x.type}:${x.label.slice(0, 40)}${x.required ? "*" : ""}`).join(" | "));
    console.log("filled:", r?.filled.map((x: any) => x.label.slice(0, 30) + "<" + x.source).join(" | "));
    console.log("missing:", r?.missing.map((x: any) => x.label.slice(0, 30)).join(" | "));
    console.log("skipped:", r?.skipped.map((x: any) => x.label.slice(0, 30) + "<" + x.reason).join(" | "));
    console.log("files:", JSON.stringify(r?.files), "steps:", JSON.stringify(t.of("step")));
  }
});
