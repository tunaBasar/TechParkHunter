import { fireEvent, render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { Button, DecisionPill, ErrorBox, Notice, Score, StageMark } from '@/ui';
import { JobCard, ProviderNote } from '@/screens/Feed';
import { ApiError } from '@/api/client';
import { Job } from '@/api/schemas';

jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {} }));
jest.mock('@/features/push', () => ({ NotificationsBell: () => null }));

const wrap = (ui: React.ReactElement) =>
  render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>{ui}</ThemeProvider>
    </SafeAreaProvider>,
  );

test('Button basılınca çağırır, meşgulken çağırmaz', async () => {
  const fn = jest.fn();
  const { rerender } = await wrap(<Button title="Kaydet" onPress={fn} />);
  await fireEvent.press(screen.getByRole('button', { name: 'Kaydet' }));
  expect(fn).toHaveBeenCalledTimes(1);
  await rerender(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>
        <Button title="Kaydet" onPress={fn} busy />
      </ThemeProvider>
    </SafeAreaProvider>,
  );
  await fireEvent.press(screen.getByRole('button', { name: 'Kaydet' }));
  expect(fn).toHaveBeenCalledTimes(1);
});

test('DecisionPill, Score ve StageMark Türkçe etiketler', async () => {
  await wrap(
    <>
      <DecisionPill decision="apply" />
      <DecisionPill decision={null} />
      <Score score={72} />
      <Score score={45} label="Puan" />
      <Score score={null} />
      <StageMark stage="interview" />
    </>,
  );
  expect(screen.getByText('Uygun')).toBeTruthy();
  expect(screen.getAllByText('Değerlendirilmedi').length).toBeGreaterThan(0);
  expect(screen.getByLabelText('Uygunluk puanı 72, uygun')).toBeTruthy();
  expect(screen.getByLabelText('Puan 45, belki')).toBeTruthy();
  expect(screen.getByText('Mülakat')).toBeTruthy();
});

test('ErrorBox mesajı gösterir ve tekrar dener', async () => {
  const retry = jest.fn();
  await wrap(<ErrorBox error={new ApiError('Sunucuya ulaşılamadı.', 0, 'network')} onRetry={retry} />);
  expect(screen.getByText('Sunucuya ulaşılamadı.')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Tekrar dene' }));
  expect(retry).toHaveBeenCalled();
  await wrap(<Notice kind="warn">Dikkat</Notice>);
  expect(screen.getByText('Dikkat')).toBeTruthy();
});

test('JobCard ilan özetini çizer ve id ile açar', async () => {
  const job = Job.parse({ id: 'j1', title: 'Backend', company: 'ACME', location: 'Ankara', source: 'linkedin', ai_eval: { score: 80, decision: 'apply', reason: 'Uygun' } });
  const open = jest.fn();
  await wrap(<JobCard job={job} onPress={open} />);
  expect(screen.getByText('Backend')).toBeTruthy();
  expect(screen.getByText('ACME')).toBeTruthy();
  expect(screen.getByText(/^Ankara, LinkedIn/)).toBeTruthy();
  expect(screen.getByText('Uygun')).toBeTruthy();
  expect(screen.getByTestId('company-logo-initials')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button'));
  expect(open).toHaveBeenCalledWith('j1');
});

test('JobCard maaş satırı ve çalışma şekli, tür çipleri', async () => {
  const job = Job.parse({ id: 'j2', title: 'Stajyer Yazılım Geliştirici', company: 'Deniz Yazılım', location: 'İzmir, Hibrit', salary: '40.000 TL', source: 'kariyer' });
  await wrap(<JobCard job={job} onPress={jest.fn()} />);
  expect(screen.getByText('40.000 TL')).toBeTruthy();
  expect(screen.getByText('Staj')).toBeTruthy();
  expect(screen.getByText('Hibrit')).toBeTruthy();
});

test('JobCard maaş yoksa satır, bilinmiyorsa çip yok', async () => {
  const job = Job.parse({ id: 'j3', title: 'Backend', company: 'ACME', location: 'Ankara', source: 'linkedin' });
  await wrap(<JobCard job={job} onPress={jest.fn()} />);
  for (const t of ['Staj', 'Tam zamanlı', 'Uzaktan', 'Hibrit', 'Ofis']) expect(screen.queryByText(t)).toBeNull();
});

test('Bugün: provider.note varsa gösterilir, yoksa eski metin', async () => {
  const { unmount } = await wrap(<ProviderNote ai="Claude" provider={{ note: "Claude'un kullanım sınırı doldu, 13:30'da devam edecek.", resets_at: '2026-12-09T10:30:00+00:00' }} />);
  expect(screen.getByText("Claude'un kullanım sınırı doldu, 13:30'da devam edecek.")).toBeTruthy();
  unmount();
  await wrap(<ProviderNote ai="Claude" provider={{}} />);
  expect(screen.getByText(/Claude bağlanamadı/)).toBeTruthy();
});
