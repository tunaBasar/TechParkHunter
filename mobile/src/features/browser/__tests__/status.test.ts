import { kbStep, route, statusLine, totals, type Frames, type KbArm, type Meta, type StatusIn } from '../bridge';
import { parseEngineMsg } from '../protocol';

const top: Meta = { frameId: 'f1', isMainFrame: true, sourceOrigin: 'https://x' };
const j = (o: object) => JSON.stringify({ v: 1, ...o });

describe('klavye kapatma', () => {
  it('yalnız fill sonrası ilk fill_result kapatır, sonrakiler kapatmaz', () => {
    let a: KbArm = new Set();
    a = kbStep(a, { t: 'fill_sent', frameId: 'f1' }).armed;
    let r = kbStep(a, { t: 'msg', frameId: 'f1', type: 'fill_result' });
    expect(r.dismiss).toBe(true);
    r = kbStep(r.armed, { t: 'msg', frameId: 'f1', type: 'fill_result' });
    expect(r.dismiss).toBe(false);
  });
  it('kullanıcı arada dokunduysa hiç kapatmaz', () => {
    let a: KbArm = kbStep(new Set(), { t: 'fill_sent', frameId: 'f1' }).armed;
    a = kbStep(a, { t: 'msg', frameId: 'f1', type: 'user_active' }).armed;
    expect(kbStep(a, { t: 'msg', frameId: 'f1', type: 'fill_result' }).dismiss).toBe(false);
  });
  it('fill almamış çerçevenin sonucu kapatmaz', () => {
    const a = kbStep(new Set(), { t: 'fill_sent', frameId: 'f1' }).armed;
    expect(kbStep(a, { t: 'msg', frameId: 'f2', type: 'fill_result' }).dismiss).toBe(false);
  });
  it('user_active mesajı çözülür', () => {
    expect(parseEngineMsg(j({ type: 'user_active' }))?.type).toBe('user_active');
  });
});

describe('durum çubuğu', () => {
  const base = (over: Partial<StatusIn> = {}): StatusIn => ({ totals: totals({}), noForm: false, asking: 0, packetWait: 'idle', ai: 'Claude', error: null, loading: false, ...over });
  const withForm = (resulted: boolean) => {
    let f: Frames = route({}, top, parseEngineMsg(j({ type: 'hello', frame: { url: 'u', top: true }, ats: null, form: { fields: [], file_inputs: [] } }))!, true).frames;
    if (resulted) {
      f = route(f, top, parseEngineMsg(j({
        type: 'fill_result',
        filled: Array.from({ length: 12 }, (_, i) => ({ key: `a${i}`, label: 'A', source: 'profile' })),
        missing: [{ key: 'b', label: 'Neden?', type: 'textarea', required: true }, { key: 'c', label: 'Maaş', type: 'text', required: false }],
        skipped: [], files: [],
      }))!, true).frames;
    }
    return totals(f);
  };
  it('form aranıyor / form yok', () => {
    expect(statusLine(base())).toEqual({ text: 'Form aranıyor', busy: true, tone: 'neutral' });
    expect(statusLine(base({ noForm: true })).text).toBe('Form yok');
    expect(statusLine(base({ noForm: true })).busy).toBe(false);
  });
  it('dolduruluyor -> sorular -> bitti', () => {
    expect(statusLine(base({ totals: withForm(false) }))).toMatchObject({ text: 'Dolduruluyor', busy: true });
    expect(statusLine(base({ totals: withForm(true), asking: 3 }))).toMatchObject({ text: 'Claude 3 soruyu yanıtlıyor', busy: true });
    expect(statusLine(base({ totals: withForm(true), ai: 'Gemini', asking: 1 })).text).toBe('Gemini 1 soruyu yanıtlıyor');
    expect(statusLine(base({ totals: withForm(true) }))).toEqual({ text: '12 doldu · 2 eksik', busy: false, tone: 'warn' });
  });
  it('CV hazırlanıyor, ekran boş kalmaz', () => {
    expect(statusLine(base({ totals: withForm(true), packetWait: 'waiting' }))).toMatchObject({ text: 'CV hazırlanıyor · 12 doldu · 2 eksik', busy: true });
    expect(statusLine(base({ packetWait: 'waiting' })).text).toBe('Form aranıyor · CV hazırlanıyor');
  });
  it('hata kısa gösterilir', () => {
    const s = statusLine(base({ totals: withForm(true), error: 'x'.repeat(200) }));
    expect(s.tone).toBe('err');
    expect(s.text.length).toBeLessThanOrEqual(60);
  });
});
