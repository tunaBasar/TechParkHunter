import { ApiError } from '@/api/client';
import { DEFAULT_ALLOWED, KNOWN_APPS, appName, sanitizeAllowed, toggleAllowed } from '../apps';
import { T } from '../texts';
import { BATCH, toPayload, uploadCapturedNotifications, type UploadDeps } from '../upload';

jest.mock('@/lib/storage', () => ({ getItem: jest.fn(async () => null), setItem: jest.fn(async () => undefined) }));

const PKG_RE = /^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$/;

function queue(n: number) {
  let items = Array.from({ length: n }, (_, i) => ({
    id: `id${i}`, package: 'com.linkedin.android', title: `T${i}`, text: 'x', posted_at: 1_700_000_000_000 + i,
  }));
  const deps: UploadDeps & { left: () => number } = {
    drain: (limit) => items.slice(0, limit),
    ack: (ids) => {
      const before = items.length;
      items = items.filter((it) => !ids.includes(it.id));
      return before - items.length;
    },
    post: jest.fn(async () => ({})),
    left: () => items.length,
  };
  return deps;
}

describe('izin listesi', () => {
  it('varsayılan yalnız bilinen iş uygulamaları', () => {
    expect(DEFAULT_ALLOWED).toEqual(KNOWN_APPS.map((a) => a.package));
    expect(DEFAULT_ALLOWED).toContain('com.linkedin.android');
    DEFAULT_ALLOWED.forEach((p) => expect(p).toMatch(PKG_RE));
    expect(new Set(DEFAULT_ALLOWED).size).toBe(DEFAULT_ALLOWED.length);
  });
  it('bilinmeyen paket eklenemez', () => {
    expect(sanitizeAllowed(['com.whatsapp', 'com.glassdoor.app'])).toEqual(['com.glassdoor.app']);
    expect(sanitizeAllowed('bozuk')).toEqual(DEFAULT_ALLOWED);
    expect(toggleAllowed([], 'com.whatsapp', true)).toEqual([]);
  });
  it('aç kapa', () => {
    const off = toggleAllowed(DEFAULT_ALLOWED, 'com.linkedin.android', false);
    expect(off).not.toContain('com.linkedin.android');
    expect(toggleAllowed(off, 'com.linkedin.android', true)).toEqual(DEFAULT_ALLOWED);
  });
  it('uygulama adı', () => {
    expect(appName('com.indeed.android.jobsearch')).toBe('Indeed');
    expect(appName('x.y')).toBe('x.y');
  });
});

describe('yükleme', () => {
  it('50şer yükler ve ack eder', async () => {
    const d = queue(120);
    const r = await uploadCapturedNotifications(d);
    expect(r).toEqual({ uploaded: 120 });
    expect(d.post).toHaveBeenCalledTimes(3);
    expect((d.post as jest.Mock).mock.calls[0][0]).toHaveLength(BATCH);
    expect(d.left()).toBe(0);
  });
  it('boş kuyrukta istek yok', async () => {
    const d = queue(0);
    expect(await uploadCapturedNotifications(d)).toEqual({ uploaded: 0 });
    expect(d.post).not.toHaveBeenCalled();
  });
  it('404te düşer, kuyruk korunur', async () => {
    const d = queue(10);
    d.post = jest.fn(async () => { throw new ApiError('yok', 404); });
    expect(await uploadCapturedNotifications(d)).toEqual({ uploaded: 0, skipped: 'unsupported' });
    expect(d.left()).toBe(10);
  });
  it('ağ hatasında ack yok', async () => {
    const d = queue(60);
    let n = 0;
    d.post = jest.fn(async () => { if (n++ > 0) throw new ApiError('ağ', 0, 'network'); return {}; });
    expect(await uploadCapturedNotifications(d)).toEqual({ uploaded: 50, skipped: 'error' });
    expect(d.left()).toBe(10);
  });
  it('yük biçimi', () => {
    const p = toPayload({ id: 'a', package: 'com.kariyer.androidproject', title: 'Yeni ilan', text: 'y'.repeat(3000), posted_at: 0 });
    expect(p).toEqual({ package: 'com.kariyer.androidproject', app: 'Kariyer.net', title: 'Yeni ilan', text: 'y'.repeat(2000), posted_at: '1970-01-01T00:00:00.000Z' });
    expect(Object.keys(p)).not.toContain('id');
  });
});

describe('metinler', () => {
  it('kısa ve parantezsiz', () => {
    expect(T.intro).toBe('LinkedIn, Indeed gibi iş uygulamalarının bildirimlerini kaydeder. Diğer uygulamaların bildirimlerine bakılmaz.');
    const all: string[] = Object.values(T).flatMap((v): string[] =>
      typeof v === 'string' ? [v] : typeof v === 'function' ? [v(3)] : [...(v as readonly string[])],
    );
    all.forEach((s) => {
      expect(s).not.toMatch(/[()]/);
      expect(s.length).toBeLessThan(130);
    });
  });
});

describe('yerel modül yokken no-op', () => {
  it('jest ortamında güvenli varsayılanlar', () => {
    const N = require('../../../../modules/tph-notify');
    expect(N.isAccessGranted()).toBe(false);
    expect(N.drain(50)).toEqual([]);
    expect(N.count()).toBe(0);
    expect(N.ack(['a'])).toBe(0);
  });
});

describe('config eklentisi', () => {
  it('servisi izin ve intent-filter ile ekler, tekrarlamaz', () => {
    const { addService, SERVICE } = require('../../../../modules/tph-notify/app.plugin.js');
    const m = { manifest: { application: [{ $: {}, service: [] as unknown[] }] } };
    addService(addService(m));
    const svc = m.manifest.application[0].service as { $: Record<string, string>; 'intent-filter': { action: { $: Record<string, string> }[] }[] }[];
    expect(svc).toHaveLength(1);
    expect(svc[0].$['android:name']).toBe(SERVICE);
    expect(svc[0].$['android:permission']).toBe('android.permission.BIND_NOTIFICATION_LISTENER_SERVICE');
    expect(svc[0].$['android:exported']).toBe('true');
    expect(svc[0]['intent-filter'][0].action[0].$['android:name']).toBe('android.service.notification.NotificationListenerService');
  });
});
