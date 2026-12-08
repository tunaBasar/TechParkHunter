import { encode, keyEventToMsg, wheelToDy } from '../protocol';

test('fiziksel klavye: karakter -> text, özel tuş -> key', () => {
  expect(keyEventToMsg({ key: 'a' })).toEqual({ type: 'text', value: 'a' });
  expect(keyEventToMsg({ key: 'ş' })).toEqual({ type: 'text', value: 'ş' });
  expect(keyEventToMsg({ key: ' ' })).toEqual({ type: 'text', value: ' ' });
  for (const k of ['Enter', 'Tab', 'Backspace', 'Escape', 'ArrowUp', 'Home', 'End', 'PageUp', 'PageDown']) {
    expect(keyEventToMsg({ key: k })).toEqual({ type: 'key', key: k });
  }
});

test('kısayollar ve bilinmeyen tuşlar tarayıcıya bırakılır', () => {
  expect(keyEventToMsg({ key: 'v', ctrlKey: true })).toBeNull();
  expect(keyEventToMsg({ key: 'c', metaKey: true })).toBeNull();
  expect(keyEventToMsg({ key: 'Shift' })).toBeNull();
  expect(keyEventToMsg({ key: 'F5' })).toBeNull();
  expect(keyEventToMsg({ key: 'a', isComposing: true })).toBeNull();
});

test('tekerlek kipleri ve yeni tuşların kodlanması', () => {
  expect(wheelToDy(100)).toBe(100);
  expect(wheelToDy(3, 1)).toBe(120);
  expect(encode({ type: 'key', key: 'PageDown' })).toBe('{"type":"key","key":"PageDown"}');
});
