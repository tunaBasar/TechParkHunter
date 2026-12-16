/**
 * İsteğe bağlı arama çalışması: başlat (409 ise mevcut çalışmayı izle), yokla, `waiting_phone` olunca
 * telefon toplamasını yap ve phone-done bildir. Bağımlılıklar dışarıdan verilir (testli).
 */
import type { SearchRun } from '@/api/schemas';

export const POLL_MS = 2500;
/** Ağ hatasında yeniden deneme beklemeleri; sonuncusu sonrakilerde tekrarlanır. */
export const RETRY_MS = [2500, 5000, 10000];
/** Ardışık hatalar bu süreyi geçerse sürüş durur. */
export const GIVE_UP_MS = 90000;
export const STOPPED_TEXT = 'Durduruldu';
export const RETRY_TEXT = 'Bağlantı koptu, yeniden deneniyor';

export type DriveDeps = {
  start: () => Promise<SearchRun>;
  /** Son çalışma; yoksa null. */
  latest: () => Promise<SearchRun | null>;
  phoneDone: (id: string, found: number) => Promise<SearchRun>;
  /** Telefon toplaması; bulunan ilan sayısı. */
  collectPhone: (runId: string) => Promise<number>;
  sleep: (ms: number) => Promise<void>;
  /** Arka plana geçildi ya da ekran kapandı: yoklama durur. */
  stopped: () => boolean;
  onUpdate: (r: SearchRun) => void;
  /** Hata durumu: 409 dışındaki istek hataları. */
  isConflict: (e: unknown) => boolean;
  /** Ağ hatası ya da 5xx: yeniden denenir. Verilmezse hiçbir hata yeniden denenmez. */
  isTransient?: (e: unknown) => boolean;
  /** Bağlantı koptu (true) ya da düzeldi (false). */
  onConnection?: (lost: boolean) => void;
  /** Saat, ms. */
  now?: () => number;
};

export const isActive = (r: SearchRun | null | undefined): r is SearchRun => !!r && (r.status === 'running' || r.status === 'waiting_phone');
export const isFinished = (r: SearchRun | null | undefined) => !!r && (r.status === 'done' || r.status === 'error' || r.status === 'cancelled');

/**
 * Çalışmayı bitene ya da durdurulana kadar sürer. `start` false ise yalnız süren çalışmaya bağlanır
 * (açılışta bekleyen zamanlanmış çalışma). Bitmiş çalışmayı döner; durdurulduysa ya da çalışma yoksa null.
 */
export async function driveRun(d: DriveDeps, start: boolean): Promise<SearchRun | null> {
  let run: SearchRun | null;
  if (start) {
    try {
      run = await d.start();
    } catch (e) {
      if (!d.isConflict(e)) throw e;
      run = await d.latest();
    }
  } else {
    run = await d.latest();
    if (!isActive(run)) return null;
  }
  const phoneSent = new Set<string>();
  const now = d.now ?? Date.now;
  let failSince: number | null = null;
  let attempt = 0;
  /** Geçici hatada artan beklemeyle yeniden dener; 90 sn aşılırsa hatayı fırlatır; durdurulursa null. */
  const retrying = async <T,>(fn: () => Promise<T>): Promise<{ v: T } | null> => {
    for (;;) {
      try {
        const v = await fn();
        if (failSince !== null) d.onConnection?.(false);
        failSince = null;
        attempt = 0;
        return { v };
      } catch (e) {
        if (!d.isTransient?.(e)) throw e;
        const t = now();
        if (failSince === null) failSince = t;
        if (t - failSince > GIVE_UP_MS) throw e;
        d.onConnection?.(true);
        await d.sleep(RETRY_MS[Math.min(attempt, RETRY_MS.length - 1)]);
        attempt += 1;
        if (d.stopped()) return null;
      }
    }
  };
  while (run) {
    d.onUpdate(run);
    if (isFinished(run)) return run;
    if (d.stopped()) return null;
    if (run.status === 'waiting_phone' && !phoneSent.has(run.id)) {
      phoneSent.add(run.id);
      let found = 0;
      try {
        found = await d.collectPhone(run.id);
      } catch {
        found = 0;
      }
      const id = run.id;
      const r = await retrying(() => d.phoneDone(id, found));
      if (!r) return null;
      run = r.v;
      continue;
    }
    await d.sleep(POLL_MS);
    if (d.stopped()) return null;
    const r = await retrying(d.latest);
    if (!r) return null;
    run = r.v;
  }
  return null;
}

/** "2'sini", "3'ünü", "10'unu": sayıya Türkçe belirtme eki. */
export function accSuffix(n: number): string {
  const last = n % 10;
  const byDigit = ['', 'ini', 'sini', 'ünü', 'ünü', 'ini', 'sını', 'sini', 'ini', 'unu'];
  if (n === 0) return "'ını";
  if (last) return `'${byDigit[last]}`;
  if (n % 1000 === 0) return "'ini";
  if (n % 100 === 0) return "'ünü";
  const tens = ['', 'unu', 'sini', 'unu', 'ını', 'sini', 'ını', 'ini', 'ini', 'ını'];
  return `'${tens[(n / 10) % 10]}`;
}

function savedLine(r: SearchRun, ai: string): string {
  const c = r.counts;
  if (!c.saved_found) return 'Kayıtlı ilan yok';
  return c.recommended ? `${ai} ${c.saved_found} kayıtlı ilandan ${c.recommended}${accSuffix(c.recommended)} önerdi` : `${ai} ${c.saved_found} kayıtlı ilana baktı, öneri yok`;
}

const SITE_LABEL: Record<string, string> = { linkedin: 'LinkedIn', indeed: 'Indeed' };
const siteLabel = (s: string) => SITE_LABEL[s.toLowerCase()] ?? s.charAt(0).toUpperCase() + s.slice(1);

/**
 * Veriyle ilerleme: "Kariyer.net · LinkedIn 4/12 · Indeed 7/12 · Claude 15/72". Biten parça kalkar.
 * `progress` yoksa ya da gösterecek parça kalmadıysa null.
 */
export function progressParts(r: SearchRun, ai = 'Claude'): string | null {
  const p = r.progress;
  if (!p) return null;
  const parts: string[] = [];
  if (p.server?.state === 'running') {
    const det = p.server.detail;
    const names = Array.isArray(det) ? det.filter(Boolean) : det ? [det] : [];
    parts.push(names.length ? names.join(', ') : 'İnternet');
  }
  if (p.phone && (p.phone.state === 'running' || p.phone.state === 'pending')) {
    for (const [site, v] of Object.entries(p.phone.sites ?? {})) {
      if (v && !(v.total > 0 && v.done >= v.total)) parts.push(`${siteLabel(site)} ${v.done}/${v.total}`);
    }
  }
  if (p.ai && p.ai.total > p.ai.done) parts.push(`${ai} ${p.ai.done}/${p.ai.total}`);
  return parts.length ? parts.join(' · ') : null;
}

const ACTIVE = ['running', 'pending'];

/** Toplama sürüyor mu (sunucu ya da telefon bitmemiş). */
export function collecting(r: SearchRun | null | undefined): boolean {
  if (!r || !isActive(r)) return false;
  const p = r.progress;
  if (!p) return r.status === 'waiting_phone';
  return ACTIVE.includes(p.server?.state ?? '') || ACTIVE.includes(p.phone?.state ?? '');
}

/** Durdur'a basınca: toplananlar varsa ve toplama sürüyorsa sor ('ask'), yoksa doğrudan durdur ('stop'). */
export function stopMode(r: SearchRun | null | undefined): 'ask' | 'stop' {
  return collecting(r) && (r?.collected_new ?? 0) > 0 ? 'ask' : 'stop';
}

export type StopDeps = {
  collectStop: (id: string) => Promise<unknown>;
  aiStop: () => Promise<boolean>;
  cancelPhone: () => void;
  /** 404/405: eski sunucu. */
  isGone: (e: unknown) => boolean;
};

/** "Puanla": toplamayı kes, toplananlar değerlendirilsin. Eski sunucuda her şeyi durdurur. 'score' | 'stopped'. */
export async function scoreCollected(id: string, d: StopDeps): Promise<'score' | 'stopped'> {
  try {
    await d.collectStop(id);
    d.cancelPhone();
    return 'score';
  } catch (e) {
    if (!d.isGone(e)) throw e;
    d.cancelPhone();
    await d.aiStop();
    return 'stopped';
  }
}

/** Tek satır ilerleme metni. Hata metni (kullanım sınırı dahil) olduğu gibi. */
export function progressText(r: SearchRun, ai = 'Claude'): string {
  const c = r.counts;
  if (r.status === 'error') return r.error || 'Arama durdu.';
  if (r.status === 'cancelled') return STOPPED_TEXT;
  if (r.status === 'done') return c.recommended ? `Bitti: ${c.recommended} yeni öneri` : 'Bitti: yeni öneri yok';
  const parts = progressParts(r, ai);
  if (parts) return parts;
  if (r.status === 'waiting_phone') return 'Telefondan LinkedIn ve Indeed toplanıyor';
  if (r.phase === 'saved') return 'Kayıtlı ilanlara bakılıyor';
  if (r.phase === 'internet' && !c.internet_found && !c.internet_evaluated && c.saved_found) return `${savedLine(r, ai)}. İnternette aranıyor`;
  return 'İnternette aranıyor';
}

/** Son çalışmanın kısa özeti. */
export function lastRunText(r: SearchRun | null | undefined, ai = 'Claude'): string | null {
  if (!r || !isFinished(r)) return null;
  const d = new Date(r.finished_at || r.started_at || '');
  const pad = (n: number) => String(n).padStart(2, '0');
  const when = Number.isNaN(d.getTime()) ? '' : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const at = when ? `Son arama ${when}` : 'Son arama';
  if (r.status === 'error') return `${at}: ${r.error || 'durdu'}`;
  if (r.status === 'cancelled') return `${at}: durduruldu`;
  const c = r.counts;
  const seen = c.saved_evaluated + c.internet_evaluated;
  return `${at}: ${ai} ${seen} ilana baktı, ${c.recommended} öneri`;
}

/**
 * Düğmenin altındaki tek satır. Hata varsa hata, çalışma sürerken ilerleme, bitmişse son çalışma özeti.
 * `run` bu oturumdaki çalışma, `last` sunucudaki son çalışma.
 */
export function searchLine(
  o: { error: string; running: boolean; run: SearchRun | null | undefined; last: SearchRun | null | undefined; lost?: boolean },
  ai = 'Claude',
): { text: string; failed: boolean } | null {
  if (o.error) return { text: o.error, failed: true };
  if (o.lost) return { text: RETRY_TEXT, failed: false };
  if (o.run && (o.run.status === 'running' || o.run.status === 'waiting_phone')) return { text: progressText(o.run, ai), failed: false };
  if (o.run?.status === 'error') return { text: progressText(o.run, ai), failed: true };
  if (o.run?.status === 'cancelled') return { text: STOPPED_TEXT, failed: false };
  const t = lastRunText(isFinished(o.run) ? o.run : o.last, ai);
  return t ? { text: t, failed: false } : null;
}

/** Bugün ekranı kayıtlı ilan satırı. */
export function savedWaitingText(n: number | null | undefined, ai = 'Claude'): string | null {
  return n && n > 0 ? `${n} kayıtlı ilan bekliyor` : null;
}
