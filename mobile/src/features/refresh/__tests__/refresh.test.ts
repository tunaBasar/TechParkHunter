import { describe, expect, it, jest } from '@jest/globals';
import { runRefresh, type Deps, type Memo, type SiteInfo } from '../run';
import { REFRESH_EVERY_MS, dueForRefresh, serialQueue, sessionDropped, shouldResend } from '../schedule';

const site = (name: string, reach = true): SiteInfo => ({ site: name, label: name.toUpperCase(), login_url: `https://${name}.com/login`, server_reachable: reach, cookie_urls: [`https://${name}.com`] });

describe('zamanlama', () => {
  it('24 saat', () => {
    const now = 10 * REFRESH_EVERY_MS;
    expect(dueForRefresh(null, now)).toBe(true);
    expect(dueForRefresh(now - REFRESH_EVERY_MS + 1, now)).toBe(false);
    expect(dueForRefresh(now - REFRESH_EVERY_MS, now)).toBe(true);
    expect(dueForRefresh(now + 5, now)).toBe(true);
  });
  it('kopma kararı', () => {
    expect(sessionDropped('logged_in', 'not_logged_in')).toBe(true);
    expect(sessionDropped('logged_in', 'blocked')).toBe(false);
    expect(sessionDropped('not_logged_in', 'not_logged_in')).toBe(false);
    expect(sessionDropped(undefined, 'not_logged_in')).toBe(false);
  });
  it('tek WebView: kuyruk aynı anda tek iş çalıştırır', async () => {
    const q = serialQueue();
    const w = () => new Promise<void>((r) => setTimeout(r, 5));
    await Promise.all([q.run(w), q.run(w), q.run(w)]);
    expect(q.maxRunning).toBe(1);
  });
});

describe('yeniden gönderim kararı', () => {
  it('Indeed asla', () => {
    expect(shouldResend({ site: 'indeed', server_reachable: true }, 'logged_in', true)).toBe(false);
    expect(shouldResend({ site: 'Indeed', server_reachable: false }, 'logged_in', true)).toBe(false);
  });
  it('koşullar', () => {
    expect(shouldResend({ site: 'linkedin', server_reachable: true }, 'logged_in', true)).toBe(true);
    expect(shouldResend({ site: 'linkedin', server_reachable: true }, 'logged_in', false)).toBe(false);
    expect(shouldResend({ site: 'linkedin', server_reachable: true }, 'not_logged_in', true)).toBe(false);
  });
});

function deps(over: Partial<Deps>, memo: Memo = {}) {
  const saved: Memo[] = [];
  const d: Deps = {
    sites: async () => [site('linkedin'), site('indeed')],
    status: async () => [{ site: 'linkedin', needs_reconnect: true }, { site: 'indeed', needs_reconnect: true }],
    probe: jest.fn(async () => 'logged_in' as const),
    resend: jest.fn(async () => {}),
    notify: jest.fn(async () => {}),
    load: async () => memo,
    save: async (m) => void saved.push(JSON.parse(JSON.stringify(m))),
    now: () => 1_000_000_000_000,
    ...over,
  };
  return { d, saved };
}

describe('runRefresh', () => {
  it('24 saatten yeni siteyi yoklamaz', async () => {
    const t = 1_000_000_000_000;
    const { d } = deps({}, { linkedin: { at: t - 1000, state: 'logged_in' }, indeed: { at: t - 1000, state: 'logged_in' } });
    const r = await runRefresh(d);
    expect(r.probed).toEqual([]);
  });
  it('bağlıyken kopunca bildirim, /platformlar', async () => {
    const { d } = deps({ probe: jest.fn(async () => 'not_logged_in' as const) }, { linkedin: { at: 0, state: 'logged_in' } });
    const r = await runRefresh(d);
    expect(r.dropped).toEqual(['linkedin']);
    expect(d.notify).toHaveBeenCalledWith('TechPark Hunter', 'LINKEDIN oturumu kapandı', '/platformlar');
  });
  it('needs_reconnect: LinkedIn gönderilir, Indeed gönderilmez', async () => {
    const { d } = deps({});
    const r = await runRefresh(d);
    expect(r.resent).toEqual(['linkedin']);
    expect(d.resend).toHaveBeenCalledTimes(1);
  });
  it('engel sonucu önceki durumu bozmaz', async () => {
    const { d, saved } = deps({ probe: jest.fn(async () => 'blocked' as const) }, { linkedin: { at: 0, state: 'logged_in' } });
    await runRefresh(d);
    expect(saved[0].linkedin.state).toBe('logged_in');
  });
});
