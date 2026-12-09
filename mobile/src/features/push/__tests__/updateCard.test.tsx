import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react-native';
import { AppUpdateCard } from '../components';

const mockOpen = jest.fn();
let mockData: any;
let mockOn = false;
jest.mock('../usePush', () => ({
  openApk: (...a: unknown[]) => mockOpen(...a),
  useAppUpdate: () => ({ data: mockData }),
  useDeviceState: () => 'pending',
  usePushStatus: () => ({}),
  useUnreadCount: () => 0,
}));
jest.mock('../../notify/enabled', () => ({ notifyCaptureEnabled: () => mockOn }));
jest.mock('@/ui/Toast', () => ({ useToast: () => jest.fn() }));

const base = { newer: true, version: '1.5.0', current: '1.4.2', notes: '', apk_url: 'https://x/a.apk' };

beforeEach(() => mockOpen.mockClear());

test('bildirimli açık ve adres var: bildirimli APK açılır', async () => {
  mockOn = true; mockData = { ...base, apk_url_notify: 'https://x/n.apk' };
  await render(<AppUpdateCard />);
  expect(screen.getByText('Kurarken Play Protect engellerse taramayı bir kez kapat.')).toBeTruthy();
  await fireEvent.press(screen.getByText("APK'yı indir"));
  expect(mockOpen.mock.calls[0][0]).toBe('https://x/n.apk');
});

test('bildirimli açık ama adres yok: uyarı ve varsayılan APK', async () => {
  mockOn = true; mockData = { ...base, apk_url_notify: null };
  await render(<AppUpdateCard />);
  expect(screen.getByText('Bu güncellemede bildirim yakalama yok.')).toBeTruthy();
  await fireEvent.press(screen.getByText("APK'yı indir"));
  expect(mockOpen.mock.calls[0][0]).toBe('https://x/a.apk');
});

test('bildirimli kapalı: bugünkü davranış', async () => {
  mockOn = false; mockData = { ...base, apk_url_notify: 'https://x/n.apk' };
  await render(<AppUpdateCard />);
  expect(screen.queryByText(/Play Protect|bildirim yakalama/)).toBeNull();
  await fireEvent.press(screen.getByText("APK'yı indir"));
  expect(mockOpen.mock.calls[0][0]).toBe('https://x/a.apk');
});

test('normal derleme, sunucu notify sürümü verdi: tek satır ve apk_url', async () => {
  mockOn = false; mockData = { ...base, variant: 'notify', apk_url_notify: 'https://x/a.apk' };
  await render(<AppUpdateCard />);
  expect(screen.getByText('Bu sürüm bildirimleri yakalar. Kurarken Play Protect engellerse taramayı bir kez kapat.')).toBeTruthy();
  await fireEvent.press(screen.getByText("APK'yı indir"));
  expect(mockOpen.mock.calls[0][0]).toBe('https://x/a.apk');
});
