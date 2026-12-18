import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { reviewLabel } from '@/screens/Queue';
import Campaign, { AddParkSheet, CampaignSettingsCard, prepareLine } from '@/screens/Campaign';
import type { Settings } from '@/api/schemas';

const mockPush = jest.fn();
jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock('@/lib/ai', () => ({ useAiName: () => 'Claude' }));
jest.mock('@/api', () => ({
  api: {
    campaign: { parks: jest.fn(), job: jest.fn(), scan: jest.fn(), scanMany: jest.fn(), cancel: jest.fn(), preview: jest.fn(), addPark: jest.fn(), prepare: jest.fn(), companies: jest.fn(), confirmSite: jest.fn(), setSite: jest.fn(), verifySites: jest.fn() },
    settings: { get: jest.fn(), put: jest.fn() },
  },
}));

const c = api.campaign as unknown as Record<string, jest.Mock>;
const st = api.settings as unknown as Record<string, jest.Mock>;
const base = { ai_eval_threshold: 60, outreach_threshold: 70, daily_invite_limit: 10, daily_email_limit: 10, cv_retention_days: 30, collect_times: [], phone_cv_cache: 10 } as Settings;
const cs = { cities_office: ['Ankara'], allow_remote: true, sector_filter: true, extra_keywords: [] as string[] };
const PARKS = [
  { slug: 'park-a', name: 'Teknopark İzmir', city: 'İzmir', firms: 96, with_email: 60, emailed: 12, replied: 2, bounced: 1, last_scan_at: '' },
  { slug: 'park-b', name: 'Örnek Teknokent', city: 'Ankara', firms: 40, with_email: 20, emailed: 0, replied: 0, bounced: 0, last_scan_at: '' },
];

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } } })}>
        <ThemeProvider>{ui}</ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

beforeEach(() => {
  Object.values(c).forEach((m) => m.mockReset());
  Object.values(st).forEach((m) => m.mockReset());
  mockPush.mockReset();
  c.parks.mockResolvedValue(PARKS);
  c.job.mockResolvedValue(null);
  c.companies.mockResolvedValue({ companies: [], counts: { unverified: 0, email_warning: 0 } });
  st.get.mockResolvedValue({ ...base, campaign_settings: cs });
});

test('park listesi ve sayılar', async () => {
  await wrap(<Campaign />);
  expect(await screen.findByText('Teknopark İzmir')).toBeTruthy();
  expect(screen.getByText('96 firma · 60 e-postalı · 12 yazıldı · 2 cevap · 1 geri döndü')).toBeTruthy();
  expect(screen.getByText('Örnek Teknokent')).toBeTruthy();
});

test('tarama ilerlemesi ve Durdur', async () => {
  c.job.mockResolvedValue({ id: 1, kind: 'scan', slug: 'park-a', state: 'running', done: 34, total: 96, detail: '', error: '' });
  c.cancel.mockResolvedValue({ ok: true });
  await wrap(<Campaign />);
  expect(await screen.findByText('Teknopark İzmir · 34/96')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Örnek Teknokent tara' }).props.accessibilityState?.disabled).toBe(true);
  await fireEvent.press(screen.getByRole('button', { name: 'Durdur' }));
  await waitFor(() => expect(c.cancel).toHaveBeenCalled());
});

test('Tara tek parkı başlatır', async () => {
  c.scan.mockResolvedValue({ ok: true });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('button', { name: 'Örnek Teknokent tara' }));
  await waitFor(() => expect(c.scan).toHaveBeenCalledWith('park-b'));
});

const bulkJob = (o: object) => ({ id: 3, kind: 'scan', slug: '', state: 'running', phase: '', done: 34, total: 96, detail: '', error: '', parks_total: 5, parks_done: 1, current_park: { slug: 'park-a', name: 'Teknopark İzmir' }, results: [], ...o });

test('seçimle toplu tarama isteği', async () => {
  c.scanMany.mockResolvedValue({ ok: true });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  await fireEvent.press(screen.getByRole('checkbox', { name: 'Örnek Teknokent seç' }));
  await fireEvent.press(screen.getByRole('button', { name: '2 parkı tara' }));
  await waitFor(() => expect(c.scanMany).toHaveBeenCalledWith(['park-a', 'park-b']));
});

test('toplu tarama ilerleme satırı ve Durdur', async () => {
  c.job.mockResolvedValue(bulkJob({}));
  c.cancel.mockResolvedValue({ ok: true });
  await wrap(<Campaign />);
  expect(await screen.findByText('2/5 · Teknopark İzmir · 34/96')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Durdur' }));
  await waitFor(() => expect(c.cancel).toHaveBeenCalled());
});

test('toplu tarama özeti ve hata satırı', async () => {
  c.job.mockResolvedValue(bulkJob({ state: 'done', parks_done: 2, results: [
    { slug: 'park-a', name: 'Teknopark İzmir', found: 96, new: 20, with_email: 10 },
    { slug: 'park-b', name: 'Örnek Teknokent', found: 0, new: 0, with_email: 0, error: 'Site açılmadı' },
  ] }));
  await wrap(<Campaign />);
  expect(await screen.findByText('1 park tarandı · 20 yeni firma · 10 e-postalı')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: '1 park taranamadı' }));
  expect(screen.getByText('Örnek Teknokent: Site açılmadı')).toBeTruthy();
});

test('eski sunucu: toplu alanlar yoksa tek park görünümü', async () => {
  c.job.mockResolvedValue({ id: 1, kind: 'scan', slug: 'park-a', state: 'running', done: 5, total: 10, detail: '', error: '' });
  await wrap(<Campaign />);
  expect(await screen.findByText('Teknopark İzmir · 5/10')).toBeTruthy();
});

const SKIP = { no_email: 0, bounced: 0, already_emailed: 12, applied: 0, suspicious: 0, out_of_city: 5, irrelevant: 0 };
const draftJob = (o: object) => ({ id: 9, kind: 'draft', slug: '', state: 'running', phase: 'write', done: 12, total: 38, detail: '', error: '', result: null, ...o });

test('hazırla öncesi tahmin satırı', async () => {
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  expect(screen.getByText('47 firma · Claude yazar ve inceler')).toBeTruthy();
});

test('ai modu: ilerleme ve Durdur', async () => {
  c.prepare.mockResolvedValue({ mode: 'ai', job_id: 9, candidates: 38, calls_estimate: 76, skipped: SKIP });
  c.cancel.mockResolvedValue({});
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  c.job.mockResolvedValue(draftJob({}));
  await fireEvent.press(screen.getByRole('button', { name: '1 taslak hazırla' }));
  expect(await screen.findByText('Claude 12/38')).toBeTruthy();
  expect(c.prepare).toHaveBeenCalledWith(['park-a'], {});
  await fireEvent.press(screen.getByRole('button', { name: 'Durdur' }));
  await waitFor(() => expect(c.cancel).toHaveBeenCalled());
});

test('ai modu bitti: sonuç satırı ve Onay kuyruğu', async () => {
  c.prepare.mockResolvedValue({ mode: 'ai', job_id: 9, candidates: 38, skipped: SKIP });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  c.job.mockResolvedValue(draftJob({ state: 'done', done: 38, result: { prepared: 38, remaining: 0, revised: 4 } }));
  await fireEvent.press(screen.getByRole('button', { name: '1 taslak hazırla' }));
  expect(await screen.findByText('38 hazır · 12 daha önce yazıldı · 5 şehir dışı')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Onay kuyruğu' }));
  expect(mockPush).toHaveBeenCalledWith('/kuyruk?kampanya=1');
});

test('limited sonu: kalan sayısı, kalanı hazırla şablon onayı ister', async () => {
  c.prepare.mockResolvedValueOnce({ mode: 'ai', job_id: 9, candidates: 38, skipped: SKIP });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  c.job.mockResolvedValue(draftJob({ state: 'limited', result: { prepared: 12, remaining: 26, revised: 0, reason: 'Sınır 14:00 açılır' } }));
  await fireEvent.press(screen.getByRole('button', { name: '1 taslak hazırla' }));
  expect(await screen.findByText(/12 hazır · 26 kaldı/)).toBeTruthy();
  c.prepare.mockResolvedValueOnce({ mode: 'needs_template_consent', reason: 'Sınır 14:00 açılır', template: { subject: 'Başvuru', body: 'Merhaba Alfa' }, candidates: 26, skipped: SKIP });
  await fireEvent.press(screen.getByRole('button', { name: 'Kalanı hazırla' }));
  expect(await screen.findByText('Merhaba Alfa')).toBeTruthy();
  expect(c.prepare).toHaveBeenLastCalledWith(['park-a'], {});
});

test('şablon onayı: Şablonla hazırla use_template ile, sonuç satırı', async () => {
  c.prepare.mockResolvedValueOnce({ mode: 'needs_template_consent', reason: 'Sağlayıcı sınırda, 14:00', template: { subject: 'Konu A', body: 'Gövde A' }, candidates: 38, skipped: SKIP });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  await fireEvent.press(screen.getByRole('button', { name: '1 taslak hazırla' }));
  expect(await screen.findByText('Sağlayıcı sınırda, 14:00')).toBeTruthy();
  expect(screen.getByText('Konu A')).toBeTruthy();
  c.prepare.mockResolvedValueOnce({ mode: 'template', prepared: 38, ids: [], skipped: SKIP });
  await fireEvent.press(screen.getByRole('button', { name: 'Şablonla hazırla' }));
  await waitFor(() => expect(c.prepare).toHaveBeenLastCalledWith(['park-a'], { use_template: true }));
  expect(await screen.findByText('38 hazır · 12 daha önce yazıldı · 5 şehir dışı')).toBeTruthy();
});

test('şablon onayında Vazgeç: taslak yazılmaz', async () => {
  c.prepare.mockResolvedValueOnce({ mode: 'needs_template_consent', reason: 'Yapay zeka bağlı değil', template: { subject: 'K', body: 'G' }, candidates: 3, skipped: SKIP });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('checkbox', { name: 'Teknopark İzmir seç' }));
  await fireEvent.press(screen.getByRole('button', { name: '1 taslak hazırla' }));
  await fireEvent.press(await screen.findByRole('button', { name: 'Vazgeç' }));
  expect(c.prepare).toHaveBeenCalledTimes(1);
});

test('kuyruk etiketleri', () => {
  expect(reviewLabel({ campaign: false, draft_source: '', review: null })).toBe('');
  expect(reviewLabel({ campaign: true, draft_source: 'template', review: null })).toBe('Şablon');
  expect(reviewLabel({ campaign: true, draft_source: 'ai', review: { ok: true, issues: [], revised: false } })).toBe('İncelendi');
  expect(reviewLabel({ campaign: true, draft_source: 'ai', review: { ok: false, issues: ['a', 'b'], revised: true } })).toBe('İncelendi · 2 düzeltme');
});

test('prepareLine bilinmeyen nedeni olduğu gibi yazar', () => {
  expect(prepareLine({ prepared: 3, skipped: { yeni_neden: 2 } })).toBe('3 hazır · 2 yeni neden');
});

test('park ekleme: önizle sonra kaydet', async () => {
  c.preview.mockResolvedValue({ found: 42, sample: [{ name: 'Alfa Yazılım', website: '', email: '', detail_url: '' }, { name: 'Beta Elektronik' }] });
  c.addPark.mockResolvedValue({ ok: true });
  const onClose = jest.fn();
  await wrap(<AddParkSheet visible onClose={onClose} />);
  const save = () => screen.getByRole('button', { name: 'Kaydet' });
  expect(save().props.accessibilityState?.disabled).toBe(true);
  await fireEvent.changeText(screen.getByLabelText('Ad'), 'Örnek Teknokent');
  await fireEvent.changeText(screen.getByLabelText('Şehir'), 'Ankara');
  await fireEvent.changeText(screen.getByLabelText('Liste adresi'), 'https://example.com/firmalar');
  await fireEvent.press(screen.getByRole('button', { name: 'Önizle' }));
  expect(await screen.findByText('42 firma bulundu')).toBeTruthy();
  expect(screen.getByText('Alfa Yazılım')).toBeTruthy();
  expect(c.preview).toHaveBeenCalledWith({ name: 'Örnek Teknokent', city: 'Ankara', list_url: 'https://example.com/firmalar' });
  await fireEvent.press(save());
  await waitFor(() => expect(c.addPark).toHaveBeenCalled());
  await waitFor(() => expect(onClose).toHaveBeenCalled());
});

test('kampanya ayarları: şehir ekle, uzaktan kapat, kaydet', async () => {
  st.put.mockImplementation(async (p: Partial<Settings>) => ({ ...base, ...p }));
  await wrap(<CampaignSettingsCard data={{ ...base, campaign_settings: { ...cs, keywords: ['x'], customized: false } }} />);
  await fireEvent.changeText(screen.getByLabelText('Ofis şehirleri'), 'İzmir');
  await fireEvent.press(screen.getByRole('button', { name: 'Ofis şehirleri ekle' }));
  await fireEvent(screen.getByRole('switch', { name: 'Uzaktan da olur' }), 'valueChange', false);
  await fireEvent.press(screen.getByRole('button', { name: 'Kaydet' }));
  await waitFor(() =>
    expect(st.put).toHaveBeenCalledWith({ campaign_settings: { ...cs, cities_office: ['Ankara', 'İzmir'], allow_remote: false } }),
  );
});

test('eski sunucu: ayar yok', async () => {
  await wrap(<CampaignSettingsCard data={base} />);
  expect(screen.getByText('Sunucu bu ayarı desteklemiyor.')).toBeTruthy();
});

test('uç yoksa 404 düşüşü', async () => {
  c.parks.mockRejectedValue(new ApiError('Not Found', 404));
  await wrap(<Campaign />);
  expect(await screen.findByText('Sunucu kampanyayı desteklemiyor')).toBeTruthy();
  expect(c.job).not.toHaveBeenCalled();
});

const CO = { id: 7, name: 'Örnek Yazılım', source: 'park-a', park_name: 'Teknopark İzmir', website: 'https://ornek.com.tr', website_source: 'domain_guess', website_verified: false, website_confidence: 0.35, website_reasons: ['Firma adı sitede geçmiyor'], contact_email: 'info@ornek.com.tr', email_warning: 'E-posta alan adı farklı' };

test('doğrulanmamış siteler: rozet, liste, Siteyi onayla', async () => {
  c.parks.mockResolvedValue([{ ...PARKS[0], unverified: 3 }, PARKS[1]]);
  c.companies.mockResolvedValue({ companies: [CO], counts: { unverified: 1, email_warning: 1 } });
  c.confirmSite.mockResolvedValue({ ...CO, website_verified: true });
  await wrap(<Campaign />);
  expect(await screen.findByText('3 doğrulanmamış')).toBeTruthy();
  expect(await screen.findByText('Örnek Yazılım')).toBeTruthy();
  expect(screen.getByText('Teknopark İzmir · %35 güven')).toBeTruthy();
  expect(screen.getByText('• Firma adı sitede geçmiyor')).toBeTruthy();
  expect(screen.getByText('E-posta alan adı farklı')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Örnek Yazılım sitesini onayla' }));
  await waitFor(() => expect(c.confirmSite).toHaveBeenCalledWith(7));
});

test('Elle gir setSite çağırır, yeniden doğrula verifySites', async () => {
  c.companies.mockResolvedValue({ companies: [CO], counts: { unverified: 1, email_warning: 0 } });
  c.setSite.mockResolvedValue(CO);
  c.verifySites.mockResolvedValue({ id: 2, kind: 'verify', state: 'queued' });
  await wrap(<Campaign />);
  await fireEvent.press(await screen.findByRole('button', { name: 'Örnek Yazılım için elle gir' }));
  await fireEvent.changeText(screen.getByLabelText('Site'), 'https://yeni.com.tr');
  await fireEvent.changeText(screen.getByLabelText('E-posta'), 'ik@yeni.com.tr');
  await fireEvent.press(screen.getByRole('button', { name: 'Örnek Yazılım sitesini kaydet' }));
  await waitFor(() => expect(c.setSite).toHaveBeenCalledWith(7, { website: 'https://yeni.com.tr', contact_email: 'ik@yeni.com.tr' }));
  await fireEvent.press(screen.getByText('Siteleri yeniden doğrula'));
  await waitFor(() => expect(c.verifySites).toHaveBeenCalledWith([]));
});
