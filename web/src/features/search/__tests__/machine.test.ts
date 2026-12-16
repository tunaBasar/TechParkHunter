import * as fs from 'fs';
import * as path from 'path';
import * as S from '@/api/schemas';
import { accSuffix, driveRun, lastRunText, progressText, scoreCollected, stopMode, savedWaitingText, searchLine, RETRY_TEXT, type DriveDeps } from '../machine';

type R = S.SearchRun;
const mk = (phase: string, status: string, counts: Partial<R['counts']> = {}, extra: Partial<R> = {}): R =>
  S.SearchRun.parse({ id: 'r1', phase, status, counts, started_at: '2026-12-09T09:00:00Z', ...extra });

class Conflict extends Error {}

function deps(seq: R[], over: Partial<DriveDeps> = {}) {
  const calls: string[] = [];
  const updates: R[] = [];
  const q = [...seq];
  const d: DriveDeps = {
    start: jest.fn(async () => {
      calls.push('start');
      return q.shift()!;
    }),
    latest: jest.fn(async () => {
      calls.push('latest');
      return q.shift() ?? null;
    }),
    phoneDone: jest.fn(async (id: string, found: number) => {
      calls.push(`phone-done:${id}:${found}`);
      return q.shift()!;
    }),
    collectPhone: jest.fn(async () => {
      calls.push('collect');
      return 7;
    }),
    sleep: jest.fn(async () => {}),
    stopped: () => false,
    onUpdate: (r) => updates.push(r),
    isConflict: (e) => e instanceof Conflict,
    ...over,
  };
  return { d, calls, updates };
}

test('durum makinesi: saved -> internet -> waiting_phone -> phone-done -> done', async () => {
  const { d, calls, updates } = deps([
    mk('saved', 'running'),
    mk('internet', 'running', { saved_found: 14, saved_evaluated: 14, recommended: 2 }),
    mk('internet', 'waiting_phone', { saved_found: 14, recommended: 2 }),
    mk('internet', 'running', { saved_found: 14, internet_found: 30, recommended: 2 }),
    mk('done', 'done', { saved_found: 14, internet_found: 30, recommended: 3 }),
  ]);
  const r = await driveRun(d, true);
  expect(r?.status).toBe('done');
  expect(calls).toEqual(['start', 'latest', 'latest', 'collect', 'phone-done:r1:7', 'latest']);
  expect(updates.map((u) => progressText(u))).toEqual([
    'Kayıtlı ilanlara bakılıyor',
    "Claude 14 kayıtlı ilandan 2'sini önerdi. İnternette aranıyor",
    'Telefondan LinkedIn ve Indeed toplanıyor',
    'İnternette aranıyor',
    'Bitti: 3 yeni öneri',
  ]);
});

test('telefon toplaması hata verirse found 0 ile phone-done gider', async () => {
  const { d, calls } = deps([mk('internet', 'waiting_phone'), mk('done', 'done')], {
    collectPhone: async () => {
      throw new Error('x');
    },
  });
  await driveRun(d, true);
  expect(calls).toEqual(['start', 'phone-done:r1:0']);
});

test('409: mevcut çalışma izlenir', async () => {
  const { d, calls } = deps([mk('internet', 'running'), mk('done', 'done')], {
    start: async () => {
      calls.push('start');
      throw new Conflict('409');
    },
  });
  const r = await driveRun(d, true);
  expect(r?.status).toBe('done');
  expect(calls).toEqual(['start', 'latest', 'latest']);
});

test('başlatma hatası (409 dışı) fırlatılır', async () => {
  const { d } = deps([], { start: async () => Promise.reject(new Error('Sunucu hatası')) });
  await expect(driveRun(d, true)).rejects.toThrow('Sunucu hatası');
});

test('error: kullanım sınırı metni olduğu gibi', async () => {
  const msg = 'Claude kullanım sınırına ulaştı, 14:00 sonra yeniden dene.';
  const { d, updates } = deps([mk('saved', 'running'), mk('saved', 'error', {}, { error: msg })]);
  const r = await driveRun(d, true);
  expect(r?.status).toBe('error');
  expect(progressText(updates[1])).toBe(msg);
  expect(progressText(mk('saved', 'error'))).toBe('Arama durdu.');
});

test('arka plan: yoklama durur, çalışma yarıda bırakılır', async () => {
  let stop = false;
  const { d, calls } = deps([mk('saved', 'running'), mk('saved', 'running')], {
    sleep: async () => {
      stop = true;
    },
    stopped: () => stop,
  });
  expect(await driveRun(d, true)).toBeNull();
  expect(calls).toEqual(['start']);
});

test('açılış: çalışma yoksa ya da bitmişse hiçbir şey yapılmaz, toplama yok', async () => {
  for (const seq of [[], [mk('done', 'done')], [mk('saved', 'error')]]) {
    const { d, calls } = deps(seq);
    expect(await driveRun(d, false)).toBeNull();
    expect(calls).toEqual(['latest']);
    expect(d.collectPhone).not.toHaveBeenCalled();
    expect(d.start).not.toHaveBeenCalled();
  }
});

test('açılış: bekleyen zamanlanmış çalışma waiting_phone ise telefon aşaması tamamlanır', async () => {
  const { d, calls } = deps([mk('internet', 'waiting_phone'), mk('done', 'done', { recommended: 1 })]);
  const r = await driveRun(d, false);
  expect(r?.status).toBe('done');
  expect(calls).toEqual(['latest', 'collect', 'phone-done:r1:7']);
});

test('masaüstü: telefon toplaması yok, eski sunucunun waiting_phone aşaması 0 ile kapanır', () => {
  expect(fs.existsSync(path.join(__dirname, '../../phonecollect'))).toBe(false);
  const src = fs.readFileSync(path.join(__dirname, '../SearchRun.tsx'), 'utf8');
  expect(src).not.toMatch(/phonecollect|features\/notify/);
  expect(src).toMatch(/collectPhone: async \(\) => 0/);
});

test('Bugün ekranında eski toplama metinleri yok, Ara var', () => {
  const src = fs.readFileSync(path.join(__dirname, '../../../screens/Feed.tsx'), 'utf8');
  expect(src).not.toMatch(/Şimdi topla|günde üç kez|api\.jobs\.collect/);
  expect(src).toMatch(/title=\{search\.running \? 'Aranıyor' : 'Ara'\}/);
});

test('ilerleme ve özet metinleri', () => {
  expect(progressText(mk('done', 'done'))).toBe('Bitti: yeni öneri yok');
  expect(progressText(mk('internet', 'running', { saved_found: 5 }))).toBe('Claude 5 kayıtlı ilana baktı, öneri yok. İnternette aranıyor');
  expect(progressText(mk('internet', 'running'))).toBe('İnternette aranıyor');
  expect(savedWaitingText(14)).toBe('14 kayıtlı ilan bekliyor');
  expect(savedWaitingText(0)).toBeNull();
  expect(lastRunText(mk('done', 'done', { saved_evaluated: 14, internet_evaluated: 6, recommended: 3 }, { finished_at: '2026-12-09T09:30:00Z' }))).toMatch(/^Son arama \d\d:\d\d: Claude 20 ilana baktı, 3 öneri$/);
  expect(lastRunText(mk('saved', 'running'))).toBeNull();
  expect([1, 2, 3, 6, 9, 10, 14, 20, 40, 100].map((n) => `${n}${accSuffix(n)}`)).toEqual(["1'ini", "2'sini", "3'ünü", "6'sını", "9'unu", "10'unu", "14'ünü", "20'sini", "40'ını", "100'ünü"]);
});

test('Activity: saved_waiting ve last_run; eski sunucuda yok', () => {
  const a = S.Activity.parse({ date: 'd', items: [], saved_waiting: 14, last_run: { id: 5, phase: 'done', status: 'done', counts: { recommended: 2 }, started_at: 's' } });
  expect(a.saved_waiting).toBe(14);
  expect(a.last_run?.id).toBe('5');
  expect(a.last_run?.counts.saved_found).toBe(0);
  const old = S.Activity.parse({ date: 'd', items: [] });
  expect(old.saved_waiting).toBeNull();
  expect(old.last_run).toBeNull();
});

const net = () => Object.assign(new Error('net'), { status: 0 });
const transient = (e: unknown) => (e as { status?: number }).status === 0 || ((e as { status?: number }).status ?? 0) >= 500;

test('ağ hatasında yoklama yeniden denenir ve sürüş sürer', async () => {
  const waits: number[] = [];
  const conn: boolean[] = [];
  let n = 0;
  const { d, updates } = deps([mk('saved', 'running'), mk('done', 'done', { recommended: 1 })], {
    sleep: async (ms) => void waits.push(ms),
    isTransient: transient,
    onConnection: (l) => void conn.push(l),
  });
  const inner = d.latest;
  d.latest = jest.fn(async () => {
    if (n++ < 2) throw net();
    return inner();
  });
  const r = await driveRun(d, true);
  expect(r?.status).toBe('done');
  expect(waits).toEqual([2500, 2500, 5000]);
  expect(conn).toEqual([true, true, false]);
  expect(updates.length).toBe(2);
});

test('phone-done sırasında 5xx yeniden denenir', async () => {
  let n = 0;
  const { d, calls } = deps([mk('internet', 'waiting_phone'), mk('done', 'done')], { isTransient: transient });
  const inner = d.phoneDone;
  d.phoneDone = jest.fn(async (id, f) => {
    if (n++ === 0) throw Object.assign(new Error('x'), { status: 503 });
    return inner(id, f);
  });
  expect((await driveRun(d, true))?.status).toBe('done');
  expect(calls).toEqual(['start', 'collect', 'phone-done:r1:7']);
});

test('ardışık hatalar 90 sn geçince hata fırlatılır, 4xx hemen', async () => {
  let t = 0;
  const waits: number[] = [];
  const { d } = deps([mk('saved', 'running')], {
    isTransient: transient,
    now: () => t,
    sleep: async (ms) => {
      waits.push(ms);
      t += ms;
    },
  });
  d.latest = jest.fn(async () => {
    throw net();
  });
  await expect(driveRun(d, true)).rejects.toThrow('net');
  expect(waits.slice(0, 4)).toEqual([2500, 2500, 5000, 10000]);
  expect(waits.reduce((a, b) => a + b, 0)).toBeGreaterThan(90000);
  expect(waits.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(100000);
  const { d: d2 } = deps([mk('saved', 'running')], { isTransient: transient });
  d2.latest = jest.fn(async () => {
    throw Object.assign(new Error('bad'), { status: 400 });
  });
  await expect(driveRun(d2, true)).rejects.toThrow('bad');
  expect(d2.latest).toHaveBeenCalledTimes(1);
});

test('searchLine: hata, ilerleme, bağlantı, son çalışma', () => {
  const done = mk('done', 'done', { saved_evaluated: 4, recommended: 1 }, { finished_at: '2026-12-09T09:30:00Z' });
  const running = mk('internet', 'running');
  expect(searchLine({ error: 'Sunucuya ulaşılamadı.', running: false, run: done, last: null })).toEqual({ text: 'Sunucuya ulaşılamadı.', failed: true });
  expect(searchLine({ error: '', running: true, run: running, last: done, lost: true })?.text).toBe(RETRY_TEXT);
  expect(searchLine({ error: '', running: true, run: running, last: done })?.text).toBe('İnternette aranıyor');
  expect(searchLine({ error: '', running: false, run: null, last: done })?.text).toMatch(/^Son arama \d\d:\d\d: Claude 4 ilana baktı, 1 öneri$/);
  expect(searchLine({ error: '', running: false, run: done, last: null })?.failed).toBe(false);
  expect(searchLine({ error: '', running: false, run: null, last: null })).toBeNull();
});

test('Activity: prefiltered alanı ve olayı; yapay zekasız başlık yanlış sayı söylemez', () => {
  const a = S.Activity.parse({ date: 'd', prefiltered: 5, items: [{ kind: 'prefiltered', text: 'Ön süzgeç 5 ilanı eledi', at: 'x' }] });
  expect(a.prefiltered).toBe(5);
  expect(a.items.map((i) => i.kind)).toEqual(['prefiltered']);
  expect(S.Activity.parse({ date: 'd', items: [] }).prefiltered ?? 0).toBe(0);
  const t = require('@/lib/ai').summaryLines(a, 'Yapay zeka').title;
  expect(t).toBe('Bugün puanlanan ilan yok');
});

test('cancelled: bitmiş sayılır, satır "Durduruldu", son arama özeti', async () => {
  const { d, calls } = deps([mk('saved', 'running'), mk('internet', 'cancelled', {}, { finished_at: '2026-12-09T09:05:00Z' })]);
  const r = await driveRun(d, true);
  expect(r?.status).toBe('cancelled');
  expect(calls).toEqual(['start', 'latest']);
  expect(progressText(r!)).toBe('Durduruldu');
  expect(searchLine({ error: '', running: false, run: r, last: null })).toEqual({ text: 'Durduruldu', failed: false });
  expect(lastRunText(r)).toMatch(/^Son arama \d\d:\d\d: durduruldu$/);
});

test('AiStop ve EvalStats.evaluating şeması; alan yoksa eski davranış', () => {
  expect(S.AiStop.parse({ stopped: true, what: ['evaluate'] })).toEqual({ stopped: true, what: ['evaluate'] });
  expect(S.AiStop.parse({ stopped: false }).what).toEqual([]);
  expect(S.EvalStats.parse({ outdated_evals: 3, evaluating: true }).evaluating).toBe(true);
  expect(S.EvalStats.parse({ outdated_evals: 3 }).evaluating).toBeUndefined();
});

describe('progress ile ilerleme satırı', () => {
  const withP = (progress: unknown, status = 'waiting_phone') => S.SearchRun.parse({ id: 1, phase: 'internet', status, started_at: '', progress });
  it('veriyle parçalar', () => {
    const r = withP({
      server: { state: 'running', detail: ['Kariyer.net'] },
      phone: { state: 'running', detail: null, sites: { linkedin: { done: 4, total: 12 }, indeed: { done: 7, total: 12 } } },
      ai: { done: 15, total: 72 },
    });
    expect(progressText(r)).toBe('Kariyer.net · LinkedIn 4/12 · Indeed 7/12 · Claude 15/72');
  });
  it('biten parça kalkar', () => {
    const r = withP(
      {
        server: { state: 'done', detail: [] },
        phone: { state: 'running', sites: { linkedin: { done: 12, total: 12 }, indeed: null } },
        ai: { done: 3, total: 9 },
      },
      'running',
    );
    expect(progressText(r)).toBe('Claude 3/9');
    expect(progressText(withP({ server: { state: 'running', detail: ['Kariyer.net', 'RemoteOK'] }, phone: { state: 'done', sites: { indeed: { done: 1, total: 5 } } }, ai: { done: 0, total: 0 } }))).toBe('Kariyer.net, RemoteOK');
  });
  it('progress yoksa ya da boşsa eski metin', () => {
    expect(progressText(withP(undefined))).toBe('Telefondan LinkedIn ve Indeed toplanıyor');
    expect(progressText(withP({ server: { state: 'done' }, phone: { state: 'done' }, ai: { done: 2, total: 2 } }))).toBe('Telefondan LinkedIn ve Indeed toplanıyor');
    expect(progressText(withP({ server: { state: 'done' } }, 'done'))).toBe('Bitti: yeni öneri yok');
  });
});

describe('Durdur > Puanla', () => {
  const run = (progress: unknown, collected_new = 5, status = 'waiting_phone') => S.SearchRun.parse({ id: 'r9', phase: 'internet', status, started_at: '', progress, collected_new });
  const P = { server: { state: 'running', detail: ['Kariyer.net'] }, phone: { state: 'running', sites: {} }, ai: { done: 3, total: 72 } };
  const d = (collectStop: () => Promise<unknown>) => {
    const calls: string[] = [];
    return {
      calls,
      deps: {
        collectStop: async (id: string) => {
          calls.push(`collect-stop ${id}`);
          return collectStop();
        },
        aiStop: async () => (calls.push('ai-stop'), true),
        cancelPhone: () => void calls.push('cancel-phone'),
        isGone: (e: unknown) => [404, 405].includes((e as { status: number }).status),
      },
    };
  };
  it('toplama sürerken ve ilan varken sorar', () => {
    expect(stopMode(run(P))).toBe('ask');
    expect(stopMode(run(undefined))).toBe('ask');
  });
  it('0 ilan ya da yalnız değerlendirme: doğrudan durdur', () => {
    expect(stopMode(run(P, 0))).toBe('stop');
    expect(stopMode(run({ server: { state: 'done' }, phone: { state: 'stopped' }, ai: { done: 3, total: 72 } }, 9, 'running'))).toBe('stop');
    expect(stopMode(null)).toBe('stop');
  });
  it('Puanla: collect-stop ve telefon iptali, ilerleme Claude 3/72', async () => {
    const { calls, deps } = d(async () => ({ ok: true, to_evaluate: 5 }));
    expect(await scoreCollected('r9', deps)).toBe('score');
    expect(calls).toEqual(['collect-stop r9', 'cancel-phone']);
    expect(progressText(run({ server: { state: 'stopped' }, phone: { state: 'stopped', sites: {} }, ai: { done: 3, total: 72 } }, 5, 'running'), 'Claude')).toBe('Claude 3/72');
  });
  it('eski sunucu 404: her şeyi durdurur', async () => {
    const { calls, deps } = d(() => Promise.reject({ status: 404 }));
    expect(await scoreCollected('r9', deps)).toBe('stopped');
    expect(calls).toEqual(['collect-stop r9', 'cancel-phone', 'ai-stop']);
  });
  it('başka hata fırlatılır', async () => {
    const { deps } = d(() => Promise.reject({ status: 500 }));
    await expect(scoreCollected('r9', deps)).rejects.toEqual({ status: 500 });
  });
});
