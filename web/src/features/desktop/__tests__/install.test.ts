import { installState } from '../install';

test('yükleme durumu', () => {
  expect(installState(true, true)).toBe('installed');
  expect(installState(false, true)).toBe('prompt');
  expect(installState(false, false)).toBe('manual');
});
