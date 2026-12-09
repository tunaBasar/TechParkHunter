/** Mobil tasarım token'larını (mobile/src/theme/tokens.ts) CSS değişkenlerine çevirir. Tek kaynak orası. */
import { dark, font, light, radius, space } from "../../../mobile/src/theme/tokens";

const kebab = (s: string) => s.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

export function themeCss(): string {
  const vars = (c: Record<string, string>) => Object.entries(c).map(([k, v]) => `--c-${kebab(k)}:${v};`).join("");
  const scale = [
    ...Object.entries(space).map(([k, v]) => `--s-${k}:${v}px;`),
    ...Object.entries(radius).map(([k, v]) => `--r-${k}:${v}px;`),
    ...Object.entries(font).map(([k, v]) => `--f-${k}:${v}px;`),
  ].join("");
  return `:root{${vars(light)}${scale}}@media (prefers-color-scheme: dark){:root{${vars(dark)}}}`;
}

export function applyTheme() {
  const el = document.createElement("style");
  el.textContent = themeCss();
  document.head.appendChild(el);
}
