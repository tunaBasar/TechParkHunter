import { parseEngineMsg, FillContext, FillProfile, encodeCmd } from '../protocol';
import { route, pendingFills, markFillSent, resetFills, totals, type Frames, type Meta } from '../bridge';
import { eaReduce, eaErrorText, INVALID_TEXT, type EaState } from '../easyApply';
import { bytesToBase64, cvFileName } from '../api';

const top: Meta = { frameId: 'f1-top', isMainFrame: true, sourceOrigin: 'http://10.0.2.2:8801' };
const ifr: Meta = { frameId: 'f2', isMainFrame: false, sourceOrigin: 'http://10.0.2.2:8802' };
const j = (o: object) => JSON.stringify({ v: 1, ...o });

describe('mesaj şemaları', () => {
  it('geçerli motor mesajlarını çözer', () => {
    expect(parseEngineMsg(j({ type: 'hello', frame: { url: 'https://x', top: true }, ats: null, form: null }))?.type).toBe('hello');
    const fr = parseEngineMsg(
      j({ type: 'fill_result', filled: [{ key: 'a', label: 'Ad', source: 'profile' }], missing: [{ key: 'b', label: 'Neden?', type: 'textarea', required: true }], skipped: [], files: [{ key: 'cv', kind: 'cv', ok: true }] }),
    );
    expect(fr?.type).toBe('fill_result');
    expect(parseEngineMsg(j({ type: 'submit_observed', url: 'u', ats: 'greenhouse', evidence: 'submit_click', edited: [{ question: 'q', value: 'v' }] }))?.type).toBe('submit_observed');
    expect(parseEngineMsg(j({ type: 'easy_apply_ready', snapshot_hash: 'h', summary: { steps: 3, fields_filled: 7 } }))?.type).toBe('easy_apply_ready');
  });
  it('bozuk, sürümsüz ya da bilinmeyen mesajı atar', () => {
    expect(parseEngineMsg('not json')).toBeNull();
    expect(parseEngineMsg(JSON.stringify({ type: 'hello', frame: { url: 'x', top: true } }))).toBeNull();
    expect(parseEngineMsg(j({ type: 'click_submit' }))).toBeNull();
    expect(parseEngineMsg(j({ type: 'submit_observed', url: 'u', evidence: 'magic' }))).toBeNull();
    expect(parseEngineMsg(j({ type: 'easy_apply_ready', snapshot_hash: '', summary: {} }))).toBeNull();
  });
  it('fill-context ve profil yanıtlarını doğrular', () => {
    const c = FillContext.parse({
      job: { id: 'j1', title: 'Dev', company: 'Acme', url: 'https://a', apply_url: 'https://a/apply', source: 'greenhouse' },
      packet: { id: 3, status: 'ready', lang: 'en', cover_letter: 'Hi', answers: [{ question: 'Why?', answer: 'Because' }], cv_url: '/api/packets/3/cv.pdf' },
      saved_answers: [{ id: 1, question: 'q', value: 'v' }],
      easy_apply: { enabled: false, remaining_today: 10, min_interval_sec: 180 },
    });
    expect(c.packet?.cv_url).toBe('/api/packets/3/cv.pdf');
    expect(FillContext.safeParse({ packet: null }).success).toBe(false);
    expect(FillProfile.parse({ first_name: 'Ada', age: 30, links: { github: 'g' }, x: null })).toEqual({ first_name: 'Ada', age: '30', 'links.github': 'g' });
  });
  it('komutlar v:1 JSON', () => {
    expect(JSON.parse(encodeCmd({ v: 1, type: 'answers', items: [{ key: 'k', value: null }] }))).toEqual({ v: 1, type: 'answers', items: [{ key: 'k', value: null }] });
  });
});

describe('köprü yönlendirmesi (frameId)', () => {
  const hello = (form: boolean) => parseEngineMsg(j({ type: 'hello', frame: { url: 'u', top: false }, ats: 'greenhouse', form: form ? { fields: [], file_inputs: [] } : null }))!;

  it('form bulan her çerçeveye bir kez fill', () => {
    let f: Frames = {};
    let r = route(f, top, hello(false), true);
    expect(r.actions).toEqual([]);
    f = r.frames;
    r = route(f, ifr, hello(true), true);
    expect(r.actions).toEqual([{ kind: 'send_fill', frameId: 'f2' }]);
    f = r.frames;
    r = route(f, ifr, hello(true), true);
    expect(r.actions).toEqual([]);
  });
  it('yük hazır değilse bekletir, sonra gönderir', () => {
    const r = route({}, ifr, hello(true), false);
    expect(r.actions).toEqual([]);
    expect(pendingFills(r.frames)).toEqual(['f2']);
    expect(pendingFills(markFillSent(r.frames, ['f2']))).toEqual([]);
  });
  it('sonuçları çerçeve başına toplar; soruları ve gözlemi doğru çerçeveyle döndürür', () => {
    let f = route({}, ifr, hello(true), true).frames;
    f = route(f, ifr, parseEngineMsg(j({ type: 'fill_result', filled: [{ key: 'a', label: 'A', source: 'p' }, { key: 'b', label: 'B', source: 'p' }], missing: [{ key: 'c', label: 'C', type: 'text', required: true }], skipped: [], files: [{ key: 'r', kind: 'cv', ok: true }] }))!, true).frames;
    f = route(f, top, parseEngineMsg(j({ type: 'fill_result', filled: [{ key: 'x', label: 'X', source: 'p' }], missing: [], skipped: [], files: [{ key: 'cl', kind: 'cover_letter', ok: false }] }))!, true).frames;
    const t = totals(f);
    expect(t).toMatchObject({ frames: 2, filled: 3, missing: 1, filesOk: 1, filesFailed: 1 });
    expect(t.missingItems[0]).toMatchObject({ key: 'c', frameId: 'f2' });
    const q = route(f, ifr, parseEngineMsg(j({ type: 'questions', items: [{ key: 'q1', label: 'Why?', type: 'text', required: false }] }))!, true);
    expect(q.actions[0]).toMatchObject({ kind: 'ask_answers', frameId: 'f2' });
    const s = route(f, ifr, parseEngineMsg(j({ type: 'submit_observed', url: 'u', ats: null, evidence: 'form_submit', edited: [] }))!, true);
    expect(s.actions[0]).toMatchObject({ kind: 'submit_observed', frameId: 'f2' });
  });
});

describe('Easy Apply durum makinesi', () => {
  const ready = { t: 'ready' as const, frameId: 'f1-top', hash: 'h1', summary: { steps: 2, fields_filled: 5 }, url: 'https://linkedin.com/jobs/1' };
  const idle: EaState = { k: 'idle' };

  it('mutlu yol: ready -> approving -> submitting -> done', () => {
    let s = eaReduce(idle, ready);
    expect(s.k).toBe('ready');
    s = eaReduce(s, { t: 'approve' });
    expect(s.k).toBe('approving');
    s = eaReduce(s, { t: 'approved', approvalId: 'a1', expiresAt: 'x' });
    expect(s).toMatchObject({ k: 'submitting', approvalId: 'a1', hash: 'h1' });
    s = eaReduce(s, { t: 'result', ok: true });
    expect(s).toMatchObject({ k: 'done', ok: true });
  });
  it('sayfa değişince kart geçersiz; onay ve sonuç yok sayılır', () => {
    let s = eaReduce(eaReduce(idle, ready), { t: 'page_changed' });
    expect(s).toEqual({ k: 'invalid', text: INVALID_TEXT });
    expect(eaReduce(s, { t: 'approve' })).toBe(s);
    s = eaReduce(eaReduce(eaReduce(idle, ready), { t: 'approve' }), { t: 'page_changed' });
    expect(s.k).toBe('invalid');
    expect(eaReduce(s, { t: 'approved', approvalId: 'a', expiresAt: 'x' }).k).toBe('invalid');
  });
  it('gönderim sürerken yeni kart ve vazgeç işlemez', () => {
    const s = eaReduce(eaReduce(eaReduce(idle, ready), { t: 'approve' }), { t: 'approved', approvalId: 'a', expiresAt: 'x' });
    expect(eaReduce(s, { ...ready, hash: 'h2' })).toBe(s);
    expect(eaReduce(s, { t: 'cancel' })).toBe(s);
  });
  it('403/429/409 Türkçe ve net', () => {
    const fail = (status: number, retryAfter?: number) => eaReduce(eaReduce(eaReduce(idle, ready), { t: 'approve' }), { t: 'approve_failed', status, retryAfter });
    expect(fail(403)).toMatchObject({ k: 'refused', text: expect.stringContaining('kapalı') });
    expect(fail(429, 600)).toMatchObject({ text: expect.stringContaining('10 dakika') });
    expect(fail(409)).toMatchObject({ text: expect.stringContaining('daha önce başvurulmuş') });
    expect(eaErrorText(429, null, 45)).toContain('45 saniye');
  });
  it('motor reddederse neden Türkçe', () => {
    const s = eaReduce(eaReduce(eaReduce(idle, ready), { t: 'approve' }), { t: 'approved', approvalId: 'a', expiresAt: 'x' });
    expect(eaReduce(s, { t: 'result', ok: false, reason: 'hash_mismatch' })).toMatchObject({ k: 'done', ok: false, text: expect.stringContaining('değişti') });
  });
});

describe('yardımcılar', () => {
  it('base64', () => {
    const enc = (s: string) => bytesToBase64(new Uint8Array([...s].map((c) => c.charCodeAt(0))));
    expect(enc('')).toBe('');
    expect(enc('f')).toBe('Zg==');
    expect(enc('fo')).toBe('Zm8=');
    expect(enc('foo')).toBe('Zm9v');
    expect(enc('%PDF-1.7')).toBe(Buffer.from('%PDF-1.7').toString('base64'));
  });
  it('CV dosya adı', () => {
    expect(cvFileName({ full_name: 'Çağrı Şen' })).toBe('Cagri_Sen_CV.pdf');
    expect(cvFileName({})).toBe('CV.pdf');
  });
});

describe('form yoksa başvuru bağlantıları', () => {
  it('open_links okunur, http olmayanlar ve 3 üstü atılır, eksikse boş', () => {
    const m = parseEngineMsg(
      j({ type: 'hello', frame: { url: 'u', top: true }, ats: null, form: null, open_links: [
        { text: 'Apply', href: 'https://gitlab.com/jobs/1' },
        { text: 'x', href: 'javascript:alert(1)' },
        { text: 'a', href: 'https://a' }, { text: 'b', href: 'https://b' }, { text: 'c', href: 'https://c' },
      ] }),
    )!;
    const r = route({}, top, m, true);
    const t = totals(r.frames);
    expect(t.frames).toBe(0);
    expect(t.seen).toBe(1);
    expect(t.openLinks.map((l) => l.href)).toEqual(['https://gitlab.com/jobs/1', 'https://a', 'https://b']);
    const old = parseEngineMsg(j({ type: 'hello', frame: { url: 'u', top: true }, ats: null, form: null }))!;
    expect(totals(route({}, top, old, true).frames).openLinks).toEqual([]);
  });
  it('CV gelince formlu çerçevelere fill yeniden gider', () => {
    const h = parseEngineMsg(j({ type: 'hello', frame: { url: 'u', top: false }, ats: null, form: { fields: [], file_inputs: [] } }))!;
    const f = route({}, ifr, h, true).frames;
    expect(pendingFills(f)).toEqual([]);
    expect(pendingFills(resetFills(f))).toEqual(['f2']);
  });
});
