/** Site profilleri: paket bölümleri, motor mesajları, sonuç satırı ve ekran akışı. Örnek kişi: Deniz Yılmaz. */
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { call } from '@/features/browser/api';
import ProfilesScreen from '../ProfilesScreen';
import { errorLine } from '../api';
import {
  addResult,
  EMPTY_TALLY,
  parseProfileMsg,
  PROFILE_URL,
  profileFillCmd,
  ProfilePack,
  reasonLabel,
  resultLine,
  sectionsOf,
} from '../logic';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn(() => Promise.resolve(true)) }));
jest.mock('@/features/browser/api', () => ({ call: jest.fn() }));
jest.mock('@/lib/ai', () => ({ useAiName: () => 'Claude' }));
const mockPush = jest.fn();
jest.mock('expo-router', () => ({ Stack: { Screen: () => null }, router: { push: (...a: unknown[]) => mockPush(...a), back: jest.fn(), replace: jest.fn(), canGoBack: () => false } }));

const callMock = call as jest.Mock;
const Clipboard = jest.requireMock('expo-clipboard') as { setStringAsync: jest.Mock };

const LINKEDIN = {
  site: 'linkedin',
  lang: 'tr',
  created_at: '2026-12-14T08:30:00+00:00',
  fields: {
    headline: 'Backend Stajyeri, Python ve FastAPI',
    about: 'Bilgisayar mühendisliği öğrencisiyim.',
    experiences: [{ title: 'Backend Stajyeri', company: 'Örnek Yazılım', start: '2025-06', end: '2025-09', description: 'REST servisleri yazdım.' }],
    education: [{ school: 'Ankara Örnek Üniversitesi', degree: 'lisans', field: 'Bilgisayar Mühendisliği', start: '2022', end: '' }],
    skills: ['Python', 'FastAPI', 'Git'],
  },
  removed: [{ section: 'about', text: 'x', reasons: ['y'] }],
  cv: { available: false, url: '', filename: '', reason: 'Önce CV oluştur.' },
};

const wrap = () =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ThemeProvider>
          <ProfilesScreen />
        </ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

describe('logic', () => {
  it('linkedin ve kariyernet bölümleri', () => {
    const l = sectionsOf('linkedin', LINKEDIN.fields);
    expect(l.texts.map((t) => t.label)).toEqual(['Başlık', 'Hakkında']);
    expect(l.experiences[0]).toEqual({ title: 'Backend Stajyeri', sub: 'Örnek Yazılım', dates: '2025-06 - 2025-09', text: 'REST servisleri yazdım.' });
    expect(l.education[0].dates).toBe('2022 - devam');
    const k = sectionsOf('kariyernet', {
      ozet: 'Python yazdım.',
      deneyimler: [{ pozisyon: 'Stajyer', firma: 'Örnek Yazılım', baslangic: '2025-06', bitis: '2025-09', aciklama: 'a' }],
      egitim: [],
      yetenekler: ['Python'],
      yabanci_diller: [{ dil: 'İngilizce', seviye: 'B2' }],
    });
    expect(k.texts[0].label).toBe('Özet');
    expect(k.languages).toEqual(['İngilizce B2']);
    expect(k.experiences[0].sub).toBe('Örnek Yazılım');
    expect(sectionsOf('indeed', { summary: 'S' }).texts[0].key).toBe('summary');
  });

  it('adresler sabit ve genel', () => {
    expect(PROFILE_URL.linkedin).toBe('https://www.linkedin.com/in/me/edit/forms/intro/');
    for (const u of Object.values(PROFILE_URL)) expect(u).toMatch(/^https:\/\//);
  });

  it('profile_fill komutu ve profile_result çözümü', () => {
    const pack = ProfilePack.parse(LINKEDIN);
    const cmd = JSON.parse(profileFillCmd('linkedin', pack, [{ kind: 'cv', name: 'Deniz_Yilmaz_CV.pdf', mime: 'application/pdf', base64: 'QQ==' }]));
    expect(cmd).toMatchObject({ v: 1, type: 'profile_fill', site: 'linkedin', files: [{ kind: 'cv' }] });
    expect(cmd.pack.fields.headline).toBe(LINKEDIN.fields.headline);
    const m = parseProfileMsg(JSON.stringify({ v: 1, type: 'profile_result', site: 'linkedin', filled: [{ field: 'headline', label: 'Başlık' }], skipped: [{ field: 'skill', reason: 'tek_tek_ekle' }] }));
    expect(m?.type).toBe('profile_result');
    expect(parseProfileMsg(JSON.stringify({ v: 1, type: 'hello', frame: { url: 'x', top: true }, form: { fields: [] } }))).toEqual({ type: 'hello', hasForm: true });
    expect(parseProfileMsg(JSON.stringify({ v: 1, type: 'hello', form: null }))).toEqual({ type: 'hello', hasForm: false });
    expect(parseProfileMsg('bozuk')).toBeNull();
  });

  it('sonuçlar birikir, dolan alan atlananlardan düşer', () => {
    const r = (filled: string[], skipped: [string, string][]) => ({
      v: 1 as const, type: 'profile_result' as const, site: 'linkedin',
      filled: filled.map((field) => ({ field, label: '' })),
      skipped: skipped.map(([field, reason]) => ({ field, reason })),
    });
    let t = addResult(EMPTY_TALLY, r(['headline'], [['about', 'alan_yok'], ['skill', 'tek_tek_ekle']]));
    t = addResult(t, r(['about'], [['headline', 'zaten_dolu']]));
    expect(t.filled).toEqual(['headline', 'about']);
    expect(t.skipped).toEqual([{ field: 'skill', reason: 'tek_tek_ekle' }]);
    expect(resultLine(t.filled.length)).toBe('2 alan dolduruldu. Kaydetmeyi sen yap.');
    expect(reasonLabel('tek_tek_ekle')).toBe('Tek tek ekle');
  });

  it('409 nedeni tek satır', () => {
    expect(errorLine(409, 'Claude kullanım\nsınırında.')).toBe('Claude kullanım sınırında.');
    expect(errorLine(0, null)).toBe('Sunucuya ulaşılamadı.');
  });
});

describe('ekran', () => {
  beforeEach(() => {
    callMock.mockReset();
    mockPush.mockReset();
    Clipboard.setStringAsync.mockClear();
  });

  it('hazırlanmamış: Hazırla tek çağrı, alanlar ve Kopyala, CV yoksa CV ekranı', async () => {
    callMock.mockImplementation(async (method: string, path: string) => {
      if (method === 'GET') return { ok: false, status: 404, detail: null, retryAfter: null };
      if (method === 'POST') return { ok: true, data: ProfilePack.parse(LINKEDIN) };
      return { ok: true, data: {} };
    });
    await wrap();
    expect(await screen.findByText('Claude hazırlar. Tek çağrı.')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('prepare'));
    expect(await screen.findByText('Backend Stajyeri, Python ve FastAPI')).toBeTruthy();
    expect(callMock.mock.calls.filter((c) => c[0] === 'POST')).toEqual([['POST', '/profiles/linkedin/prepare', expect.anything(), {}]]);
    expect(screen.getByText('Ankara Örnek Üniversitesi')).toBeTruthy();
    expect(screen.getByText('Python, FastAPI, Git')).toBeTruthy();
    await fireEvent.press(screen.getAllByText('Kopyala')[0]);
    await waitFor(() => expect(Clipboard.setStringAsync).toHaveBeenCalledWith('Backend Stajyeri, Python ve FastAPI'));
    expect(screen.getByText('Önce CV oluştur.')).toBeTruthy();
    await fireEvent.press(screen.getByText('CV ekranı'));
    expect(mockPush).toHaveBeenCalledWith('/hayat-belgesi');
    await fireEvent.press(screen.getByTestId('open-site'));
    expect(mockPush).toHaveBeenCalledWith({ pathname: '/site-profilleri/tarayici', params: { site: 'linkedin' } });
  });

  it('409: neden tek satır, hiçbir şey gösterilmez', async () => {
    callMock.mockImplementation(async (method: string) =>
      method === 'GET' ? { ok: false, status: 404, detail: null, retryAfter: null } : { ok: false, status: 409, detail: 'Sağlayıcı kullanım sınırında.', retryAfter: null },
    );
    await wrap();
    await fireEvent.press(await screen.findByTestId('prepare'));
    expect(await screen.findByText('Sağlayıcı kullanım sınırında.')).toBeTruthy();
    expect(screen.queryByTestId('delete')).toBeNull();
  });

  it('Sil onaydan sonra DELETE çağırır', async () => {
    callMock.mockImplementation(async (method: string) => (method === 'GET' ? { ok: true, data: ProfilePack.parse(LINKEDIN) } : { ok: true, data: { ok: true } }));
    await wrap();
    await fireEvent.press(await screen.findByTestId('delete'));
    const sils = await screen.findAllByText('Sil');
    await fireEvent.press(sils[sils.length - 1]);
    await waitFor(() => expect(callMock).toHaveBeenCalledWith('DELETE', '/profiles/linkedin', expect.anything()));
    await waitFor(() => expect(screen.queryByTestId('delete')).toBeNull());
  });
});
