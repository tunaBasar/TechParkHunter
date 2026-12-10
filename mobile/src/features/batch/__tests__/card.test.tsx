import { fireEvent, render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { call } from '@/features/browser/api';
import { BatchProgressView, BatchSuggestView, fetchCurrent, fetchSuggested, startError } from '../BatchCard';
import { SuggestedItem } from '../api';
import { parseEngineMsg } from '@/features/browser/protocol';
import { batchOption, batchSubmitCmd, route, type Meta } from '@/features/browser/bridge';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('@/features/browser/api', () => ({ call: jest.fn() }));

const callMock = call as jest.Mock;

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>{ui}</ThemeProvider>
    </SafeAreaProvider>,
  );

const items = ['1', '2', '3'].map((id) => SuggestedItem.parse({ job_id: id, title: `Backend ${id}`, company: `Firma ${id}`, score: 80, reason: 'Go' }));

test('öneri kartı: başlık sağlayıcı adıyla, hepsi seçili, seçim düğmeyi günceller', async () => {
  const onStart = jest.fn();
  await wrap(<BatchSuggestView ai="Claude" items={items} onStart={onStart} />);
  expect(screen.getByText('Claude 3 ilana başvurmanı öneriyor')).toBeTruthy();
  expect(screen.getAllByRole('checkbox', { checked: true })).toHaveLength(3);
  await fireEvent.press(screen.getByRole('checkbox', { name: 'Backend 2, Firma 2' }));
  await fireEvent.press(screen.getByRole('button', { name: '2 ilana başvur' }));
  expect(onStart).toHaveBeenCalledWith(['1', '3']);
});

test('hiçbiri seçili değilse başvur düğmesi çağırmaz', async () => {
  const onStart = jest.fn();
  await wrap(<BatchSuggestView ai="Claude" items={items.slice(0, 1)} onStart={onStart} />);
  await fireEvent.press(screen.getByRole('checkbox', { name: 'Backend 1, Firma 1' }));
  await fireEvent.press(screen.getByRole('button', { name: '0 ilana başvur' }));
  expect(onStart).not.toHaveBeenCalled();
});

test('açık parti: ilerleme ve Devam', async () => {
  const onContinue = jest.fn();
  await wrap(<BatchProgressView text="2/6 · GitLab · Dolduruluyor" onContinue={onContinue} />);
  expect(screen.getByText('2/6 · GitLab · Dolduruluyor')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Devam' }));
  expect(onContinue).toHaveBeenCalledTimes(1);
});

test('parti mesajı olduğu gibi gösterilir', async () => {
  await wrap(<BatchProgressView text="1/3 · Acme · Yapay zeka bekleniyor" message="Claude kullanım sınırında, 14:00'te devam" onContinue={jest.fn()} />);
  expect(screen.getByText("Claude kullanım sınırında, 14:00'te devam")).toBeTruthy();
});

describe('uç yoksa (404) düşüş', () => {
  beforeEach(() => callMock.mockReset());
  it('öneri ve açık parti null döner, kart gizlenir', async () => {
    callMock.mockResolvedValue({ ok: false, status: 404, detail: null, retryAfter: null });
    await expect(fetchSuggested()).resolves.toBeNull();
    await expect(fetchCurrent()).resolves.toBeNull();
  });
  it('öneriler gelir', async () => {
    callMock.mockResolvedValue({ ok: true, data: { items, skipped: [] } });
    await expect(fetchSuggested()).resolves.toHaveLength(3);
    expect(callMock).toHaveBeenCalledWith('GET', '/apply/batch/suggested', expect.anything());
  });
  it('başlatma hataları kısa metin', () => {
    expect(startError(409)).toBe('Açık bir parti var');
    expect(startError(404)).toBe('Sunucu toplu başvuruyu desteklemiyor');
    expect(startError(500)).toBe('Parti başlatılamadı');
  });
});

describe('motor protokolü: toplu', () => {
  const top: Meta = { frameId: 'f1', isMainFrame: true, sourceOrigin: 'https://x' };
  const j = (o: object) => JSON.stringify({ v: 1, ...o });
  it('fill_result.complete eylem üretir', () => {
    const m = parseEngineMsg(j({ type: 'fill_result', filled: [], missing: [], complete: { ok: false, blockers: ['Ülke', 'KVKK onayı'] } }))!;
    const r = route({}, top, m, true);
    expect(r.actions).toEqual([{ kind: 'fill_complete', frameId: 'f1', ok: false, blockers: ['Ülke', 'KVKK onayı'] }]);
  });
  it('eski motor: complete yoksa eylem yok', () => {
    const m = parseEngineMsg(j({ type: 'fill_result', filled: [], missing: [] }))!;
    expect(route({}, top, m, true).actions).toEqual([]);
  });
  it('batch_submit_result başarısız neden taşır', () => {
    const m = parseEngineMsg(j({ type: 'batch_submit_result', ok: false, reason: 'changed' }))!;
    expect(route({}, top, m, true).actions).toEqual([{ kind: 'batch_submit_result', frameId: 'f1', ok: false, reason: 'changed' }]);
  });
  it('batch_submit_result çözülür', () => {
    const m = parseEngineMsg(j({ type: 'batch_submit_result', ok: true }))!;
    expect(route({}, top, m, true).actions).toEqual([{ kind: 'batch_submit_result', frameId: 'f1', ok: true, reason: null }]);
  });
  it('fill options: fill-context.batch olduğu gibi, yoksa hiç', () => {
    const ctx = { batch: { id: 'b2', auto_submit: true, expires_at: '2026-12-11T09:00:00Z', token: 't-1' } };
    expect(batchOption(ctx)).toEqual({ batch: { id: 'b2', auto_submit: true, expires_at: '2026-12-11T09:00:00Z', token: 't-1' } });
    expect(batchOption({ batch: null })).toEqual({});
    expect(batchOption(null)).toEqual({});
  });
  it('batch_submit yalnız token fill-context\'ten, otomatik açık ve form tamamsa', () => {
    const ctx = { batch: { id: 'b2', auto_submit: true, expires_at: null, token: 't-1' } };
    expect(batchSubmitCmd(ctx, '42', true)).toEqual({ v: 1, type: 'batch_submit', batch_id: 'b2', job_id: '42', token: 't-1' });
    expect(batchSubmitCmd(ctx, '42', false)).toBeNull();
    expect(batchSubmitCmd({ batch: { ...ctx.batch, token: null } }, '42', true)).toBeNull();
    expect(batchSubmitCmd({ batch: { ...ctx.batch, auto_submit: false } }, '42', true)).toBeNull();
    expect(batchSubmitCmd({ batch: null }, '42', true)).toBeNull();
  });
});
