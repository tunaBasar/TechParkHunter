import { describe, expect, it } from "vitest";
import { fillMsg, setup } from "./helpers";

const HTML = `<form><label for="fn">First name</label><input id="fn" name="fn">
<label>Last name <input name="ln" required></label><input type="email" placeholder="Email">
<label for="q">Favourite colour?</label><input id="q" name="q" required>
<button type="submit">Submit application</button></form>`;

describe("temel", () => {
  it("hello, doldurma, fill_result, questions", () => {
    const { t, $ } = setup(HTML);
    const h = t.last("hello");
    expect(h.form.fields.map((f: any) => f.label)).toEqual(["First name", "Last name", "Email", "Favourite colour?"]);
    expect(h.frame.top).toBe(true);
    t.deliver(fillMsg());
    expect($("#fn").value).toBe("Deniz");
    expect($("[name=ln]").value).toBe("Yılmaz");
    expect($("[type=email]").value).toBe("deniz.yilmaz@example.com");
    const r = t.last("fill_result");
    expect(r.filled).toHaveLength(3);
    expect(r.missing.map((m: any) => m.label)).toEqual(["Favourite colour?"]);
    expect($("#q").style.outline).toContain("solid");
    const q = t.last("questions");
    expect(q.items[0].label).toBe("Favourite colour?");
    t.deliver({ type: "answers", items: [{ key: q.items[0].key, value: "Mavi" }] });
    expect($("#q").value).toBe("Mavi");
    expect(t.last("fill_result").filled.find((f: any) => f.source === "server")).toBeTruthy();
    expect($("#q").style.outline).toBe("");
    expect(t.of("submit_observed")).toHaveLength(0);
  });
});
