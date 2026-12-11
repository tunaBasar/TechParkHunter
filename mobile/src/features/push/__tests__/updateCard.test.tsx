import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react-native';
import { AppUpdateCard } from '../components';

const mockOpen = jest.fn();
let mockData: any;
jest.mock('../usePush', () => ({
  openApk: (...a: unknown[]) => mockOpen(...a),
  useAppUpdate: () => ({ data: mockData }),
  useDeviceState: () => 'pending',
  usePushStatus: () => ({}),
  useUnreadCount: () => 0,
}));
jest.mock('@/ui/Toast', () => ({ useToast: () => jest.fn() }));

const base = { newer: true, version: '1.5.0', current: '1.4.2', notes: '', apk_url: 'https://x/a.apk' };

beforeEach(() => mockOpen.mockClear());

test('eski alanlar gelse de kart yalnız sürüm ve notları gösterir, apk_url açılır', async () => {
  mockData = { ...base, notes: 'yeni', variant: 'notify', apk_url_notify: 'https://x/n.apk' };
  await render(<AppUpdateCard />);
  expect(screen.getByText('Sürüm 1.5.0')).toBeTruthy();
  expect(screen.getByText('Yüklü: 1.4.2, yeni')).toBeTruthy();
  expect(screen.queryByText(/Play Protect|yakala/)).toBeNull();
  await fireEvent.press(screen.getByText("APK'yı indir"));
  expect(mockOpen.mock.calls[0][0]).toBe('https://x/a.apk');
});
