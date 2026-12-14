import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import * as Clipboard from 'expo-clipboard';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import Assistant from '@/screens/Assistant';
import { __resetAssistantStores } from '@/features/assistant/store';

let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), useLocalSearchParams: () => mockParams }));
jest.mock('@/lib/ai', () => ({ useAiName: () => 'Claude' }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn(() => Promise.resolve()) }));
jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('@/api', () => ({
  api: {
    assistant: { send: jest.fn(), threads: jest.fn(), thread: jest.fn(), remove: jest.fn() },
    jobs: { get: jest.fn() },
  },
}));

const a = api.assistant as unknown as Record<string, jest.Mock>;
const jobs = api.jobs as unknown as Record<string, jest.Mock>;
const reply = (text: string) => ({ thread_id: 't1', message: { id: 1, role: 'assistant', text, created_at: '' } });

const wrap = async () =>
  await render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
        <ThemeProvider>
          <Assistant />
        </ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

beforeEach(() => {
  jest.clearAllMocks();
  __resetAssistantStores();
  mockParams = {};
  a.threads.mockResolvedValue([]);
  jobs.get.mockResolvedValue({ id: 'j1', title: 'Backend Geliştirici', company: 'Örnek A.Ş.' });
});

describe('Assistant', () => {
  it('mesaj gönderir, yanıtı gösterir, yazıyor göstergesi çıkar', async () => {
    let done: (v: unknown) => void = () => {};
    a.send.mockReturnValue(new Promise((r) => (done = r)));
    await wrap();
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'Merhaba');
    await fireEvent.press(screen.getByText('Gönder'));
    expect(await screen.findByTestId('typing')).toBeTruthy();
    expect(screen.getByText('Merhaba')).toBeTruthy();
    done(reply('Selam, nasıl yardım edeyim?'));
    expect(await screen.findByText('Selam, nasıl yardım edeyim?')).toBeTruthy();
    expect(screen.queryByTestId('typing')).toBeNull();
    expect(a.send).toHaveBeenCalledWith({ text: 'Merhaba', thread_id: null, job_id: null });
  });

  it('409 nedenini tek satır gösterir ve metni geri koyar', async () => {
    a.send.mockRejectedValue(new ApiError('Kullanım sınırı doldu.', 409));
    await wrap();
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'Selam');
    await fireEvent.press(screen.getByText('Gönder'));
    expect(await screen.findByText('Kullanım sınırı doldu.')).toBeTruthy();
    expect(screen.getByTestId('assistant-input').props.value).toBe('Selam');
  });

  it('ilan çipini gösterir ve job_id gönderir', async () => {
    mockParams = { job: 'j1' };
    a.send.mockResolvedValue(reply('Evet.'));
    await wrap();
    expect(await screen.findByText('Backend Geliştirici · Örnek A.Ş.')).toBeTruthy();
    await fireEvent.press(screen.getByText('Bu ilana başvurayım mı?'));
    await waitFor(() => expect(a.send).toHaveBeenCalledWith({ text: 'Bu ilana başvurayım mı?', thread_id: null, job_id: 'j1' }));
  });

  it('ilan yokken ilan önerisi çıkmaz, diğer ikisi çıkar', async () => {
    await wrap();
    expect(screen.queryByText('Bu ilana başvurayım mı?')).toBeNull();
    expect(screen.getByText('Gelen cevaplara bak')).toBeTruthy();
    expect(screen.getByText('Bu hafta neye odaklanayım?')).toBeTruthy();
  });

  it('Kopyala yanıtı panoya alır', async () => {
    a.send.mockResolvedValue(reply('Taslak metin'));
    await wrap();
    await fireEvent.press(screen.getByText('Gelen cevaplara bak'));
    await fireEvent.press(await screen.findByText('Kopyala'));
    await waitFor(() => expect(Clipboard.setStringAsync).toHaveBeenCalledWith('Taslak metin'));
  });

  it('geçmişten sohbet siler', async () => {
    a.threads.mockResolvedValue([{ id: 't9', title: 'Eski sohbet', job_id: null, updated_at: '' }]);
    a.remove.mockResolvedValue({ ok: true });
    await wrap();
    await fireEvent.press(screen.getByText('Geçmiş'));
    expect(await screen.findByText('Eski sohbet')).toBeTruthy();
    await fireEvent.press(screen.getByLabelText('Sohbeti sil'));
    await await screen.findByText('Sohbet silinsin mi?');
    await fireEvent.press(screen.getAllByText('Sil').at(-1)!);
    await waitFor(() => expect(a.remove).toHaveBeenCalledWith('t9'));
  });
});
