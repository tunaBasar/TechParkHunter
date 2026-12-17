import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { QueueCard } from '@/screens/Queue';
import { HumanizeReview, runHumanizeBatch } from '@/screens/HumanizeReview';
import { HumanizeCard } from '@/screens/Settings';
import type { HumanizeResult, QueueItem } from '@/api/schemas';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), useLocalSearchParams: () => ({}) }));
jest.mock('@/api', () => ({
  api: {
    queue: { humanize: jest.fn(), humanizeAccept: jest.fn(), revert: jest.fn() },
    humanize: { get: jest.fn(), put: jest.fn() },
  },
}));

const q = api.queue as unknown as Record<string, jest.Mock>;
const h = api.humanize as unknown as Record<string, jest.Mock>;
const item = (o: Partial<QueueItem> = {}) =>
  ({ id: 7, type: 'email', status: 'draft', company: 'Örnek A.Ş.', body: 'Merhaba', subject: 'Başvuru', to_addr: 'ik@example.com', warnings: [], ...o }) as unknown as QueueItem;
const res = (o: Partial<HumanizeResult> = {}) => ({ ok: true, id: 7, body: 'Selam, yeni', original: 'Merhaba', subject: 'S', fixes: ['Madde işareti kaldırıldı'], dropped: [{ metin: 'Eski cümle', neden: ['yeni bilgi'] }], warnings: ['Firma bilgisi doğrulanamadı'], ...o }) as HumanizeResult;
const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 1200, height: 800 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
        <ThemeProvider>{ui}</ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );
const card = (r: QueueItem, p: Partial<React.ComponentProps<typeof QueueCard>> = {}) => wrap(<QueueCard r={r} selected={false} onToggle={() => {}} onEdit={() => {}} onRemove={() => {}} onUnapprove={() => {}} {...p} />);

beforeEach(() => {
  [q, h].forEach((o) => Object.values(o).forEach((m) => m.mockReset()));
});

const BTN = { name: 'Humanize et' };

test('düğme yalnız düzenlenebilir e-posta taslağında', async () => {
  await card(item({ status: 'failed' }));
  expect(await screen.findByRole('button', BTN)).toBeTruthy();
});
test('gönderilmiş ve LinkedIn taslağında düğme yok', async () => {
  await card(item({ status: 'sent' }));
  expect(await screen.findByText('Örnek A.Ş.')).toBeTruthy();
  expect(screen.queryByRole('button', BTN)).toBeNull();
});
test('Geri al revert çağırır', async () => {
  const onRevert = jest.fn();
  await card(item({ can_revert: true }), { onRevert });
  fireEvent.press(await screen.findByRole('button', { name: 'Geri al' }));
  expect(onRevert).toHaveBeenCalled();
});

test('karşılaştırma: Kabul et accept çağırır, Vazgeç istek atmaz', async () => {
  q.humanizeAccept.mockResolvedValue({});
  const onClose = jest.fn();
  await wrap(<HumanizeReview entries={[{ item: { id: 7, company: 'Örnek A.Ş.' }, res: res() }]} onClose={onClose} />);
  expect(await screen.findByText('Eski metin')).toBeTruthy();
  expect(screen.getByText('Eski cümle (yeni bilgi)', { exact: false })).toBeTruthy();
  fireEvent.press(screen.getByRole('button', { name: 'Kabul et' }));
  await waitFor(() => expect(q.humanizeAccept).toHaveBeenCalledWith(7, { body: 'Selam, yeni', original: 'Merhaba' }));
});
test('Vazgeç hiçbir istek atmaz', async () => {
  await wrap(<HumanizeReview entries={[{ item: { id: 7, company: 'Örnek A.Ş.' }, res: res() }]} onClose={() => {}} />);
  fireEvent.press(await screen.findByRole('button', { name: 'Vazgeç' }));
  expect(q.humanizeAccept).not.toHaveBeenCalled();
  expect(q.humanize).not.toHaveBeenCalled();
});

test('toplu akış sırayla çağırır, hatayı kaydeder', async () => {
  let active = 0;
  let maxActive = 0;
  const order: number[] = [];
  const call = jest.fn(async (id: number) => {
    active++;
    maxActive = Math.max(maxActive, active);
    order.push(id);
    await Promise.resolve();
    active--;
    if (id === 2) throw new Error('sınır');
    return res({ id });
  });
  const prog: string[] = [];
  const out = await runHumanizeBatch([{ id: 1, company: 'A' }, { id: 2, company: 'B' }, { id: 3, company: 'C' }], call, (k, n) => prog.push(`${k}/${n}`));
  expect(order).toEqual([1, 2, 3]);
  expect(maxActive).toBe(1);
  expect(prog).toEqual(['0/3', '1/3', '2/3', '3/3']);
  expect(out[1].error).toBe('sınır');
  expect(out[0].res).toBeTruthy();
});

test('Ayarlar: Varsayılana dön prompt "" gönderir', async () => {
  h.get.mockResolvedValue({ prompt: 'özel', default_prompt: 'varsayılan', custom: true, auto: false });
  h.put.mockResolvedValue({ prompt: 'varsayılan', default_prompt: 'varsayılan', custom: false, auto: false });
  await wrap(<HumanizeCard />);
  fireEvent.press(await screen.findByRole('button', { name: 'Varsayılana dön' }));
  await waitFor(() => expect(h.put).toHaveBeenCalledWith({ prompt: '' }));
  expect(await screen.findByText('Varsayılan prompt kullanılıyor')).toBeTruthy();
});
test('Ayarlar: anahtar auto gönderir', async () => {
  h.get.mockResolvedValue({ prompt: 'p', default_prompt: 'd', custom: false, auto: false });
  h.put.mockResolvedValue({ prompt: 'p', default_prompt: 'd', custom: false, auto: true });
  await wrap(<HumanizeCard />);
  fireEvent(await screen.findByRole('switch', { name: 'Yeni taslakları otomatik humanize et' }), 'valueChange', true);
  await waitFor(() => expect(h.put).toHaveBeenCalledWith({ auto: true }));
});
