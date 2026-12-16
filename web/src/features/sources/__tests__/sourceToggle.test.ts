import fs from 'fs';
import path from 'path';

test('kaynak aç/kapa sonrası ilan sorguları tazelenir', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'SourcesSection.tsx'), 'utf8');
  const m = src.match(/invalidate: \[(\['sources'\][^\n]*)\]/);
  expect(m).not.toBeNull();
  expect(m![1]).toContain("['jobs']");
});
