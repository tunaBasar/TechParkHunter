import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { QueueCard } from '@/screens/Queue';
import type { QueueItem } from '@/api/schemas';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), useLocalSearchParams: () => ({}) }));
jest.mock('@/api', () => ({ api: { queue: { humanize: jest.fn(), patch: jest.fn() } } }));

const q = api.queue as unknown as Record<string, jest.Mock>;
const item = (o: Partial<QueueItem> = {}) =>
  ({ id: 7, type: 'email', status: 'draft', company: 'Örnek A.Ş.', body: 'Merhaba', subject: 'Başvuru', to_addr: 'ik@example.com', warnings: [], ...o }) as unknown as QueueItem;
const wrap = (r: QueueItem) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
        <ThemeProvider>
          <QueueCard r={r} selected={false} onToggle={() => {}} onEdit={() => {}} onRemove={() => {}} onUnapprove={() => {}} />
        </ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

beforeEach(() => Object.values(q).forEach((m) => m.mockReset()));

const BTN = { name: 'Doğallaştır' };

test('düğme düzenlenebilir e-posta taslağında (hata durumu dahil)', async () => {
  await wrap(item({ status: 'failed' }));
  expect(await screen.findByRole('button', BTN)).toBeTruthy();
});

test('gönderilmiş taslakta düğme yok', async () => {
  await wrap(item({ status: 'sent' }));
  expect(await screen.findByText('Örnek A.Ş.')).toBeTruthy();
  expect(screen.queryByRole('button', BTN)).toBeNull();
});

test('LinkedIn davetinde düğme yok', async () => {
  await wrap(item({ type: 'linkedin_invite' }));
  expect(await screen.findByText('Örnek A.Ş.')).toBeTruthy();
  expect(screen.queryByRole('button', BTN)).toBeNull();
});

test('önizleme, Kullan patch çağırır', async () => {
  q.humanize.mockResolvedValue({ ok: true, body: 'Selam, yeni', original: 'Merhaba', changes: ['Sadeleşti'], dropped: [{ metin: 'Eski cümle', neden: ['yeni bilgi'] }], applied: false });
  q.patch.mockResolvedValue({});
  await wrap(item());
  fireEvent.press(await screen.findByRole('button', BTN));
  expect(await screen.findByText('Değişenler')).toBeTruthy();
  expect(screen.getByText('Denetimin çıkardığı cümleler')).toBeTruthy();
  fireEvent.press(screen.getByRole('button', { name: 'Kullan' }));
  await waitFor(() => expect(q.patch).toHaveBeenCalledWith(7, { body: 'Selam, yeni' }));
});
