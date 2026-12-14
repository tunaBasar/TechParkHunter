import { act, renderHook, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { mergeKnown, parseKnown, shownPhone, usePhoneStatus, type Probe } from '../lastPhone';
import { connectButton, lastCheckText, phoneLine, serverLine } from '../status';
import { canSendCookies } from '@/features/weblogin/cookies';
import { LiveSites } from '@/api/schemas';

const mockMem = new Map<string, string>();
jest.mock('@/lib/storage', () => ({
  getItem: jest.fn(async (k: string) => mockMem.get(k) ?? null),
  setItem: jest.fn(async (k: string, v: string | null) => {
    if (v == null) mockMem.delete(k);
    else mockMem.set(k, v);
  }),
}));

const site = { server_reachable: true };

describe('son bilinen telefon sonucu', () => {
  it('kesin sonuç değiştirir, bilinmiyor korur', () => {
    const k = { r: 'logged_in' as const, at: 1 };
    expect(mergeKnown(k, 'unknown', 5)).toBe(k);
    expect(mergeKnown(k, 'none', 5)).toBe(k);
    expect(mergeKnown(k, undefined, 5)).toBe(k);
    expect(mergeKnown(k, 'not_logged_in', 5)).toEqual({ r: 'not_logged_in', at: 5 });
    expect(parseKnown('{bozuk')).toBeNull();
    expect(parseKnown(JSON.stringify({ r: 'unknown', at: 1 }))).toBeNull();
  });
  it('kontrol sürerken son bilinen gösterilir, düğme ve işaret tutarlı', () => {
    const k = { r: 'logged_in' as const, at: 1 };
    expect(shownPhone(k, undefined, true)).toBe('logged_in');
    expect(phoneLine(site, shownPhone(k, undefined, true)).tone).toBe('ok');
    expect(connectButton(shownPhone(k, undefined, true), false).title).toBe('Yeniden bağlan');
    expect(shownPhone(null, undefined, true)).toBe('checking');
    expect(connectButton(shownPhone({ r: 'not_logged_in', at: 1 }, 'unknown', false), false)).toEqual({ primary: true, title: 'Bağlan' });
    expect(lastCheckText(null, true)).toBeNull();
    expect(lastCheckText(Date.UTC(2026, 11, 14, 10, 0), false)).toMatch(/^Son kontrol: /);
    expect(lastCheckText(Date.UTC(2026, 11, 14, 10, 0), true)).toMatch(/^Yeniden kontrol ediliyor/);
  });
});

describe('usePhoneStatus: ekrandan çıkıp girme', () => {
  beforeEach(() => mockMem.clear());
  const wrap = (qc: QueryClient) => ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

  it('yeniden girişte işaret hemen görünür, arka kontrol bitmeden kaybolmaz', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    const first = await renderHook(() => usePhoneStatus('anbeankampus', async (): Promise<Probe> => 'logged_in', true), { wrapper: wrap(qc) });
    await waitFor(() => expect(first.result.current.shown).toBe('logged_in'));
    await first.unmount();

    // Yeni oturum: önbellek boş (uygulama yeniden açıldı), kontrol uzun sürüyor.
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    let release: (r: Probe) => void = () => {};
    const slow = () => new Promise<Probe>((res) => { release = res; });
    const again = await renderHook(() => usePhoneStatus('anbeankampus', slow, true), { wrapper: wrap(qc2) });
    await waitFor(() => expect(again.result.current.shown).toBe('logged_in'));
    expect(again.result.current.checking).toBe(true);
    expect(connectButton(again.result.current.shown, false).title).toBe('Yeniden bağlan');
    // Kontrol zaman aşımıyla belirsiz biterse son bilinen kalır.
    await act(async () => release('unknown'));
    await waitFor(() => expect(again.result.current.checking).toBe(false));
    expect(again.result.current.shown).toBe('logged_in');
  });

  it('kontrol hata verirse son bilinen kalır', async () => {
    mockMem.set('tph_phone_techcareer', JSON.stringify({ r: 'logged_in', at: 1 }));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    const h = await renderHook(() => usePhoneStatus('techcareer', async () => { throw new Error('aborted'); }, true), { wrapper: wrap(qc) });
    await waitFor(() => expect(h.result.current.failed).toBe(true));
    expect(h.result.current.shown).toBe('logged_in');
  });

  it('yenileme işareti de günceller: oturum kapanınca Bağlan', async () => {
    mockMem.set('tph_phone_toptalent', JSON.stringify({ r: 'logged_in', at: 1 }));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    const h = await renderHook(() => usePhoneStatus('toptalent', async (): Promise<Probe> => 'not_logged_in', true), { wrapper: wrap(qc) });
    await waitFor(() => expect(h.result.current.shown).toBe('not_logged_in'));
    expect(phoneLine(site, h.result.current.shown).tone).toBe('warn');
    expect(connectButton(h.result.current.shown, false)).toEqual({ primary: true, title: 'Bağlan' });
    expect(JSON.parse(mockMem.get('tph_phone_toptalent')!).r).toBe('not_logged_in');
  });
});

describe('yalnız telefon siteleri site kaydından', () => {
  it('store_cookies false: çerez gitmez, sunucu satırı yok', () => {
    const [tc] = LiveSites.parse([{ site: 'techcareer', label: 'Techcareer', login_url: 'https://www.techcareer.net/auth/sign-in', cookie_urls: ['https://www.techcareer.net'], server_reachable: true, check: 'phone', store_cookies: false }]);
    expect(canSendCookies(tc)).toBe(false);
    expect(serverLine(tc, undefined)).toBeNull();
    const [yh] = LiveSites.parse([{ site: 'youthall', label: 'Youthall', login_url: 'https://www.youthall.com/youth/login/' }]);
    expect(yh.store_cookies).toBe(true);
    expect(canSendCookies(yh)).toBe(true);
  });
});
