import { fireEvent, render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { RescoreLine } from '@/screens/Feed';
import { RESCORE_TIMEOUT_MS } from '@/api';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('@/features/push', () => ({ NotificationsBell: () => null }));

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>{ui}</ThemeProvider>
    </SafeAreaProvider>,
  );
const base = { outdated: 14, busy: false, msg: '', canStop: true, stopping: false, onRescore: jest.fn(), onStop: jest.fn() };

test('boşta: tek bağlantı, Durdur yok', async () => {
  const onRescore = jest.fn();
  await wrap(<RescoreLine {...base} onRescore={onRescore} />);
  await fireEvent.press(screen.getByText('14 ilanı yeniden puanla'));
  expect(onRescore).toHaveBeenCalledTimes(1);
  expect(screen.queryByText('Durdur')).toBeNull();
});

test('sürerken: yeniden puanla basılamaz, Durdur çağırır', async () => {
  const onStop = jest.fn();
  await wrap(<RescoreLine {...base} busy onStop={onStop} />);
  expect(screen.queryByText('14 ilanı yeniden puanla')).toBeNull();
  expect(screen.getByText('Yeniden puanlanıyor')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Durdur' }));
  expect(onStop).toHaveBeenCalledTimes(1);
});

test('uç yoksa (404) Durdur görünmez; durdurulunca satır', async () => {
  await wrap(<RescoreLine {...base} busy canStop={false} msg="Durduruldu" />);
  expect(screen.queryByText('Durdur')).toBeNull();
  expect(screen.getByText('Durduruldu')).toBeTruthy();
});

test('yeniden puanlama zaman aşımı 10 dk', () => {
  expect(RESCORE_TIMEOUT_MS).toBe(600_000);
});
