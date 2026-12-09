import { z } from 'zod';
import { ApiError, configure, onUnauthorized, qs, request } from '@/api/client';
import { api } from '@/api';

const mockFetch = jest.fn();
(globalThis as { fetch: unknown }).fetch = mockFetch;
const res = (status: number, body: unknown) => ({
  ok: status >= 200 && status < 300,
  status,
  text: async () => (body === undefined ? '' : JSON.stringify(body)),
  json: async () => body,
  blob: async () => new Blob(),
});

beforeEach(() => {
  mockFetch.mockReset();
  configure({ server: 'https://srv.test', token: 'tok' });
});

test('Bearer token ve JSON gövdesiyle istek atar, yanıtı şemayla döner', async () => {
  mockFetch.mockResolvedValue(res(200, { text: 'merhaba', updated_at: null }));
  const r = await api.profile.put('merhaba');
  expect(r).toEqual({ text: 'merhaba', updated_at: '' });
  const [url, init] = mockFetch.mock.calls[0];
  expect(url).toBe('https://srv.test/api/profile/prompt');
  expect(init.method).toBe('PUT');
  expect(init.headers.Authorization).toBe('Bearer tok');
  expect(JSON.parse(init.body)).toEqual({ text: 'merhaba' });
});

test('giriş uçları token göndermez ve verilen sunucuyu kullanır', async () => {
  mockFetch.mockResolvedValue(res(200, { initialized: false, setup_code_required: true }));
  await api.auth.status('https://baska.test');
  const [url, init] = mockFetch.mock.calls[0];
  expect(url).toBe('https://baska.test/api/auth/status');
  expect(init.headers.Authorization).toBeUndefined();
});

test('backend detail mesajını ApiError olarak atar', async () => {
  mockFetch.mockResolvedValue(res(409, { detail: 'Bu ilana zaten başvuruldu.' }));
  await expect(api.packets.applied('p1')).rejects.toMatchObject({ status: 409, message: 'Bu ilana zaten başvuruldu.' });
});

test('401 token’ı siler ve onUnauthorized çağırır', async () => {
  const cb = jest.fn();
  onUnauthorized(cb);
  mockFetch.mockResolvedValue(res(401, { detail: 'Oturum geçersiz' }));
  await expect(api.settings.get()).rejects.toBeInstanceOf(ApiError);
  expect(cb).toHaveBeenCalledTimes(1);
  onUnauthorized(null);
});

test('biçim uymazsa schema hatası ve [zod] günlüğü', async () => {
  const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
  mockFetch.mockResolvedValue(res(200, { jobs: 'yanlış' }));
  await expect(api.jobs.list()).rejects.toMatchObject({ kind: 'schema' });
  expect(spy.mock.calls[0][0]).toMatch(/^\[zod\] GET \/jobs\//);
  spy.mockRestore();
});

test('ağ hatası Türkçe mesajla network türünde', async () => {
  mockFetch.mockRejectedValue(new TypeError('Network request failed'));
  await expect(request('GET', '/x', z.unknown())).rejects.toMatchObject({ kind: 'network', status: 0 });
});

test('qs boş değerleri atar ve kodlar', () => {
  expect(qs({ a: 1, b: '', c: null, d: 'ş k' })).toBe('?a=1&d=%C5%9F%20k');
  expect(qs({})).toBe('');
});

test('403 sabit yetki mesajını atar', async () => {
  mockFetch.mockResolvedValue(res(403, { detail: 'Yalnızca yönetici.' }));
  await expect(api.admin.users()).rejects.toMatchObject({ status: 403, message: 'Bu işlem için yetkin yok.' });
});

test('hesap silme şifreyi gövdede gönderir', async () => {
  mockFetch.mockResolvedValue(res(200, { ok: true }));
  await api.account.remove('gizli');
  const [url, init] = mockFetch.mock.calls[0];
  expect(url).toBe('https://srv.test/api/account');
  expect(init.method).toBe('DELETE');
  expect(JSON.parse(init.body)).toEqual({ password: 'gizli' });
});

test('varsayılan zaman aşımı: GET 30 sn, POST 120 sn, aşımda ağ hatası', async () => {
  jest.useFakeTimers();
  try {
    mockFetch.mockImplementation((_u: string, init: { signal: AbortSignal }) =>
      new Promise((_r, rej) => init.signal.addEventListener('abort', () => rej(new Error('abort')))),
    );
    const get = request('GET', '/x', z.any());
    const gp = expect(get).rejects.toMatchObject({ status: 0, kind: 'network', message: expect.stringContaining('Sunucuya ulaşılamadı') });
    await jest.advanceTimersByTimeAsync(30_000);
    await gp;
    const post = request('POST', '/x', z.any(), { body: {} });
    let settled = false;
    const pp = expect(post).rejects.toMatchObject({ status: 0 }).then(() => (settled = true));
    await jest.advanceTimersByTimeAsync(119_000);
    expect(settled).toBe(false);
    await jest.advanceTimersByTimeAsync(1_000);
    await pp;
  } finally {
    jest.useRealTimers();
  }
});

test('fetch abort ile bitmese de kesin zaman aşımı ağ hatası verir', async () => {
  jest.useFakeTimers();
  try {
    mockFetch.mockImplementation(() => new Promise(() => {})); // asılı kalan istek, abort'u yok sayar
    const p = api.auth.status('https://srv.test');
    const got = expect(p).rejects.toMatchObject({ kind: 'network', status: 0, message: 'Sunucuya ulaşılamadı. İnternet bağlantını ve sunucu adresini kontrol et.' });
    jest.advanceTimersByTime(15_000);
    await got;
    const g = request('GET', '/x', z.unknown());
    const got2 = expect(g).rejects.toBeInstanceOf(ApiError);
    jest.advanceTimersByTime(30_000);
    await got2;
  } finally {
    jest.useRealTimers();
  }
});

test('jobs.list sort=fit gönderir', async () => {
  mockFetch.mockResolvedValue(res(200, { jobs: [], total: 0 }));
  await api.jobs.list({ limit: 100, sort: 'fit' });
  expect(mockFetch.mock.calls[0][0]).toBe('https://srv.test/api/jobs/?limit=100&sort=fit');
});
