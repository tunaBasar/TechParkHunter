import { act, renderHook } from '@testing-library/react-native';
import { useHiddenPage } from '../HiddenPage';
import { serialQueue } from '@/features/refresh/schedule';

describe('gizli sayfa ekrandan çıkınca', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('bekleyen iş hemen biter, kuyruk tıkanmaz', async () => {
    const q = serialQueue();
    const h = await renderHook(() => useHiddenPage());
    const first = q.run(() => h.result.current.load('https://anbeankampus.co/giris', '', 25_000));
    const second = q.run(() => h.result.current.load('https://toptalent.co/', '', 25_000));
    await act(async () => { await Promise.resolve(); });
    await act(async () => { await h.unmount(); });
    let done = 0;
    void first.then(() => { done += 1; });
    void second.then(() => { done += 1; });
    await act(async () => { jest.advanceTimersByTime(1000); await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); });
    expect(done).toBe(2);
    await expect(first).resolves.toBeNull();
    expect(h.result.current.alive()).toBe(false);
    await expect(h.result.current.load('https://x.example/', '')).resolves.toBeNull();
    

  });
});
