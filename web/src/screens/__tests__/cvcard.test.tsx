import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { pickFile } from '@/lib/pick';
import CvCard from '@/features/cv/CvCard';
import { STEPS } from '@/screens/Wizard';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn(), replace: jest.fn() }) }));
jest.mock('@/lib/pick', () => ({ pickFile: jest.fn(), DOC_TYPES: [] }));
jest.mock('@/api', () => ({ api: { cv: { get: jest.fn(), upload: jest.fn(), remove: jest.fn() } } }));

const cv = api.cv as unknown as Record<string, jest.Mock>;
const pick = pickFile as jest.Mock;
const EMPTY = { present: false, filename: null, uploaded_at: null, text_chars: 0, skills: [] };
const FULL = { present: true, filename: 'Deniz_CV.pdf', uploaded_at: '2026-12-16T09:00:00Z', text_chars: 900, skills: ['Java', 'PostgreSQL'] };

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 1200, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } } })}>
        <ThemeProvider>{ui}</ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

beforeEach(() => {
  Object.values(cv).forEach((m) => m.mockReset());
  pick.mockReset();
});

test('sihirbazda Mevcut CV adımı Hayat Belgesinden sonra', () => {
  expect(STEPS.indexOf('Mevcut CV')).toBe(STEPS.indexOf('Hayat Belgesi') + 1);
});

test('CV yoksa açıklama ve yükleme', async () => {
  cv.get.mockResolvedValueOnce(EMPTY).mockResolvedValue(FULL);
  pick.mockResolvedValue({ uri: 'blob:x', name: 'Deniz_CV.pdf', mimeType: 'application/pdf', file: null });
  cv.upload.mockResolvedValue({ ...FULL, rescored: 3 });
  await wrap(<CvCard />);
  expect(screen.getByText('ATS önce puanı bu CV\'den hesaplanır.')).toBeTruthy();
  expect(await screen.findByText(/CV yüklenmedi/)).toBeTruthy();
  fireEvent.press(screen.getByText('CV.pdf seç ve yükle'));
  await waitFor(() => expect(cv.upload).toHaveBeenCalled());
  expect(await screen.findByText('Tanınan beceriler: Java, PostgreSQL')).toBeTruthy();
  expect(screen.getByText(/Deniz_CV\.pdf/)).toBeTruthy();
});

test('PDF olmayan dosya reddedilir', async () => {
  cv.get.mockResolvedValue(EMPTY);
  pick.mockResolvedValue({ uri: 'blob:x', name: 'notlar.txt', file: null });
  await wrap(<CvCard />);
  fireEvent.press(await screen.findByText('CV.pdf seç ve yükle'));
  await waitFor(() => expect(pick).toHaveBeenCalled());
  expect(cv.upload).not.toHaveBeenCalled();
});

test('Sil onayla', async () => {
  cv.get.mockResolvedValueOnce(FULL).mockResolvedValue(EMPTY);
  cv.remove.mockResolvedValue({ ...EMPTY, rescored: 3 });
  await wrap(<CvCard />);
  fireEvent.press(await screen.findByText('Sil'));
  await screen.findByText('CV silinsin mi?');
  const btns = screen.getAllByText('Sil');
  fireEvent.press(btns[btns.length - 1]);
  await waitFor(() => expect(cv.remove).toHaveBeenCalled());
  expect(await screen.findByText(/CV yüklenmedi/)).toBeTruthy();
});
