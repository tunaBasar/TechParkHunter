import { fireEvent, render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { EmailRetryNotice, QueueCard } from '@/screens/Queue';
import * as S from '@/api/schemas';

jest.mock('@/features/notifications', () => ({ NotificationsBell: () => null }));

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>{ui}</ThemeProvider>
    </SafeAreaProvider>,
  );

test('email_retry: uyarı metni ve Şimdi tekrar dene çağırır', async () => {
  const onRetry = jest.fn();
  const retry = { error: 'İnternet bağlantısı yok ya da Gmail\'e ulaşılamıyor.', since: '2026-12-18T07:00:00Z', last_attempt_at: '2026-12-18T07:05:00Z', next_attempt_at: '2026-12-18T07:10:00Z', attempts: 3 };
  await wrap(<EmailRetryNotice retry={retry} onRetry={onRetry} />);
  expect(screen.getByText(/Mail gönderilemedi: İnternet bağlantısı yok/)).toBeTruthy();
  expect(screen.getByText(/3\. deneme/)).toBeTruthy();
  await fireEvent.press(screen.getByText('Şimdi tekrar dene'));
  expect(onRetry).toHaveBeenCalledTimes(1);
});

test('onaylı mailde hata "Bekliyor:" olarak görünür', async () => {
  const r = S.QueueItem.parse({ id: 1, type: 'email', status: 'approved', company: 'Acme', error: 'Gmail yok' });
  const noop = jest.fn();
  await wrap(<QueueCard r={r} selected={false} onToggle={noop} onEdit={noop} onRemove={noop} onUnapprove={noop} />);
  expect(screen.getByText('Bekliyor: Gmail yok')).toBeTruthy();
});

test('doğrulanmamış siteden gelen kartta uyarı ve Siteyi onayla', async () => {
  const onConfirm = jest.fn();
  const r = S.QueueItem.parse({ id: 2, type: 'email', status: 'draft', company: 'Örnek Yazılım', tk_company_id: 7, unverified_site: true });
  const noop = jest.fn();
  await wrap(<QueueCard r={r} selected={false} onToggle={noop} onEdit={noop} onRemove={noop} onUnapprove={noop} onConfirmSite={onConfirm} />);
  expect(screen.getByText('Alıcı doğrulanmamış bir siteden geldi.')).toBeTruthy();
  await fireEvent.press(screen.getByText('Siteyi onayla'));
  expect(onConfirm).toHaveBeenCalledTimes(1);
});
