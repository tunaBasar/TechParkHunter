import { dark, light, type Colors } from '../tokens';

const lum = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
};
const ratio = (a: string, b: string) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

const PAIRS: [keyof Colors, keyof Colors][] = [
  ['text', 'bg'], ['text', 'surface'], ['muted', 'bg'], ['muted', 'surface'], ['faint', 'surface'],
  ['onPrimary', 'primary'], ['primary', 'surface'], ['primary', 'bg'], ['onPrimarySoft', 'primarySoft'],
  ['pink', 'pinkBg'], ['apply', 'applyBg'], ['maybe', 'maybeBg'], ['skip', 'skipBg'], ['danger', 'dangerBg'], ['info', 'infoBg'],
  ['stageApplied', 'surface'], ['stageReplied', 'surface'], ['stageInterview', 'surface'], ['stageOffer', 'surface'], ['stageRejected', 'surface'],
];

test.each([['açık', light], ['koyu', dark]] as const)('%s palet WCAG AA', (_n, c) => {
  for (const [fg, bg] of PAIRS) {
    const r = ratio(c[fg], c[bg]);
    if (r < 4.5) throw new Error(`${fg}/${bg} ${r.toFixed(2)}`);
  }
});

test('açık palet mor: birincil çivit, zemin lavanta', () => {
  expect(light.primary).toBe('#4F46E5');
  expect(light.surface).toBe('#FFFFFF');
});
