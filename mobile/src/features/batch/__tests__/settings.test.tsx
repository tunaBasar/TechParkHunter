import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { AUTO_SUBMIT_CONFIRM, AUTO_SUBMIT_LABEL, AutoSubmitCard } from '@/screens/Settings';
import type { Settings } from '@/api/schemas';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('expo-sharing', () => ({ shareAsync: jest.fn() }));
jest.mock('expo-file-system', () => ({ File: class {}, Paths: {} }));
jest.mock('@/features/push', () => ({ PushStatusRow: () => null, NotificationsBell: () => null }));
jest.mock('@/features/notify', () => ({ NotifyCaptureCard: () => null, NOTIFY_TEXT: { title: '' }, notifyCaptureEnabled: () => false }));
jest.mock('@/lib/cvCache', () => ({ clearCvCache: jest.fn(), listCachedCvs: () => [], openCachedFile: jest.fn() }));
jest.mock('@/lib/auth', () => ({ useAuth: () => ({ signOut: jest.fn(), server: '' }) }));
jest.mock('@/api', () => ({ api: { settings: { put: jest.fn() } } }));

const put = api.settings.put as jest.Mock;
const base = { ai_eval_threshold: 60, outreach_threshold: 70, daily_invite_limit: 10, daily_email_limit: 10, cv_retention_days: 30, collect_times: [], phone_cv_cache: 10 } as Settings;

const wrap = (data: Settings) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
        <ThemeProvider>
          <AutoSubmitCard data={data} />
        </ThemeProvider>
      </QueryClientProvider>
    </SafeAreaProvider>,
  );

beforeEach(() => put.mockReset().mockImplementation(async (p: Partial<Settings>) => ({ ...base, ...p })));

test('varsayılan kapalı; açarken tek cümlelik onay, onaylanınca kaydeder', async () => {
  await wrap({ ...base, batch_auto_submit: false });
  const sw = screen.getByRole('switch', { name: AUTO_SUBMIT_LABEL });
  expect(sw.props.value).toBe(false);
  await fireEvent(sw, 'valueChange', true);
  expect(put).not.toHaveBeenCalled();
  expect(screen.getByText(AUTO_SUBMIT_CONFIRM)).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Aç' }));
  await waitFor(() => expect(put).toHaveBeenCalledWith({ batch_auto_submit: true }));
});

test('onayda Vazgeç: kaydetmez, kapalı kalır', async () => {
  await wrap({ ...base, batch_auto_submit: false });
  await fireEvent(screen.getByRole('switch', { name: AUTO_SUBMIT_LABEL }), 'valueChange', true);
  await fireEvent.press(screen.getByRole('button', { name: 'Vazgeç' }));
  expect(put).not.toHaveBeenCalled();
  expect(screen.getByRole('switch', { name: AUTO_SUBMIT_LABEL }).props.value).toBe(false);
});

test('kapatırken onay sormaz', async () => {
  await wrap({ ...base, batch_auto_submit: true });
  await fireEvent(screen.getByRole('switch', { name: AUTO_SUBMIT_LABEL }), 'valueChange', false);
  await waitFor(() => expect(put).toHaveBeenCalledWith({ batch_auto_submit: false }));
});

test('eski sunucu (alan yok): anahtar pasif', async () => {
  await wrap(base);
  expect(screen.getByText('Sunucu bu ayarı desteklemiyor.')).toBeTruthy();
  expect(screen.getByRole('switch', { name: AUTO_SUBMIT_LABEL }).props.disabled).toBe(true);
});
