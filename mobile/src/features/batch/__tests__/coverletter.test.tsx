/** Toplu başvuruda ön yazı (WORKER_RULES "Toplu başvuruda Claude kullanımı"): "Ön yazı yaz", kart satırı. */
import { fireEvent, render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { call } from '@/features/browser/api';
import { coverLetterFile, utf8Base64 } from '@/features/browser/bridge';
import { Batch, BatchItem, SuggestedItem } from '../api';
import { BatchSuggestView } from '../BatchCard';
import { NeedsUserLine, writeCoverLetter } from '../BatchScreen';
import { cardLine, COVER_BLOCKER, needsCoverLetter, needsLine, start, step, STATE_TEXT } from '../machine';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('@/features/browser/api', () => ({ call: jest.fn() }));
jest.mock('@/features/browser/BrowserScreen', () => ({ __esModule: true, default: () => null }));
jest.mock('expo-router', () => ({ Stack: { Screen: () => null }, router: { back: jest.fn(), replace: jest.fn(), canGoBack: () => false }, useRouter: () => ({ push: jest.fn() }) }));

const callMock = call as jest.Mock;
const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>{ui}</ThemeProvider>
    </SafeAreaProvider>,
  );

const item = (job_id: string) => BatchItem.parse({ job_id, title: `İlan ${job_id}`, company: `Firma ${job_id}`, state: 'queued', packet_status: 'ready' });

test('kart satırı: başlamadan önce "13 ilan · 13 CV", seçimle güncellenir', async () => {
  expect(cardLine(13)).toBe('13 ilan · 13 CV');
  const items = ['1', '2', '3'].map((id) => SuggestedItem.parse({ job_id: id, title: `Backend ${id}`, company: `Firma ${id}` }));
  await wrap(<BatchSuggestView ai="Claude" items={items} onStart={jest.fn()} />);
  expect(screen.getByText('3 ilan · 3 CV')).toBeTruthy();
  await fireEvent.press(screen.getByRole('checkbox', { name: 'Backend 2, Firma 2' }));
  expect(screen.getByText('2 ilan · 2 CV')).toBeTruthy();
});

test('paket hazırlanırken metin aynen "CV hazırlanıyor"', () => {
  expect(STATE_TEXT.preparing).toBe('CV hazırlanıyor');
});

describe('Ön yazı yaz akışı', () => {
  beforeEach(() => callMock.mockReset());

  it('yalnız zorunlu ön yazı engelinde düğme; yeniden doldurma tamam ve otomatikse gönderime geçer', () => {
    let r = start(Batch.parse({ id: 'b1', status: 'running', auto_submit: true, items: [item('1'), item('2')] }));
    r = step(r.state, { t: 'complete', ok: false, blockers: ['Ülke'] });
    expect(needsCoverLetter(r.state)).toBe(false);
    r = step(r.state, { t: 'complete', ok: false, blockers: [COVER_BLOCKER, 'Ülke'] });
    expect(r.state.phase).toBe('needs_user');
    expect(needsCoverLetter(r.state)).toBe(true);
    expect(needsLine(r.state)).toBe('Ön yazı · Ülke');
    expect(r.reports).toEqual([{ job_id: '1', state: 'needs_user', reason: 'Ön yazı · Ülke' }]);
    // ön yazı yazıldı, form yeniden dolduruldu, motor tamam dedi ve batch_submit yolladı
    r = step(r.state, { t: 'complete', ok: true, blockers: [], submitting: true });
    expect(r.state.phase).toBe('submitting');
    expect(needsCoverLetter(r.state)).toBe(false);
  });

  it('otomatik kapalıysa engel kalkar, Gönder kullanıcıda', () => {
    let r = start(Batch.parse({ id: 'b1', status: 'running', auto_submit: false, items: [item('1')] }));
    r = step(r.state, { t: 'complete', ok: false, blockers: [COVER_BLOCKER] });
    r = step(r.state, { t: 'complete', ok: true, blockers: [], submitting: false });
    expect(r.state.phase).toBe('needs_user');
    expect(r.state.blockers).toEqual([]);
    expect(needsLine(r.state)).toBe("Gönder'e sen bas");
  });

  it('uç: POST /jobs/{id}/packet/cover-letter; 409 metni aynen, diğerleri kısa', async () => {
    callMock.mockResolvedValueOnce({ ok: true, status: 200, data: {} });
    await expect(writeCoverLetter('j 1')).resolves.toBeNull();
    expect(callMock).toHaveBeenCalledWith('POST', '/jobs/j%201/packet/cover-letter', expect.anything());
    callMock.mockResolvedValueOnce({ ok: false, status: 409, detail: "Claude'un kullanım sınırı doldu, 18:00'da yeniden açılır.", retryAfter: null });
    await expect(writeCoverLetter('j1')).resolves.toBe("Claude'un kullanım sınırı doldu, 18:00'da yeniden açılır.");
    callMock.mockResolvedValueOnce({ ok: false, status: 0, detail: null, retryAfter: null });
    await expect(writeCoverLetter('j1')).resolves.toBe('Ön yazı yazılamadı');
  });

  it('satır: düğme yalnız ön yazı engelinde, basınca çağırır, hata gösterilir', async () => {
    const onWrite = jest.fn();
    const v = await wrap(<NeedsUserLine text="Ön yazı" cover onWrite={onWrite} error="Ön yazı yazılamadı" />);
    await fireEvent.press(screen.getByRole('button', { name: 'Ön yazı yaz' }));
    expect(onWrite).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Ön yazı yazılamadı')).toBeTruthy();
    await v.rerender(
      <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
        <ThemeProvider><NeedsUserLine text="Ülke" cover={false} onWrite={onWrite} /></ThemeProvider>
      </SafeAreaProvider>,
    );
    expect(screen.queryByRole('button', { name: 'Ön yazı yaz' })).toBeNull();
  });

  it('dosya alanı için ön yazı düz metin dosyası olur (UTF-8)', () => {
    expect(utf8Base64('Merhaba')).toBe('TWVyaGFiYQ==');
    expect(utf8Base64('ğü')).toBe('xJ/DvA==');
    const f = coverLetterFile('Merhaba', 'Deniz_Yilmaz_CV.pdf');
    expect(f).toEqual({ kind: 'cover_letter', name: 'Deniz_Yilmaz_On_Yazi.txt', mime: 'text/plain', base64: 'TWVyaGFiYQ==' });
    expect(coverLetterFile('  ', 'x.pdf')).toBeNull();
  });
});
