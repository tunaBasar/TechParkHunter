import { notifyCaptureEnabled } from '../enabled';
import { Platform } from 'react-native';
import { render } from '@testing-library/react-native';
import appConfig from '../../../../app.config';
import { NotifyCaptureCard } from '../NotifyCaptureCard';
import { NotifyUploader } from '../NotifyUploader';
import { uploadCapturedNotifications } from '../upload';
import * as Native from '../../../../modules/tph-notify';

jest.mock('@/lib/storage', () => ({ getItem: jest.fn(async () => null), setItem: jest.fn(async () => undefined) }));
jest.mock('@/lib/auth', () => ({ useAuth: () => ({ token: 't' }) }));
jest.mock('../../../../modules/tph-notify', () => ({
  tphNotifyAvailable: true, isAccessGranted: jest.fn(() => true), count: jest.fn(() => 0), recent: jest.fn(() => []),
  drain: jest.fn(() => []), ack: jest.fn(() => 0), setAllowedPackages: jest.fn(), openAccessSettings: jest.fn(), openAppDetails: jest.fn(),
}));

const PLUGIN = './modules/tph-notify/app.plugin.js';
const build = () => (appConfig as any)({ config: {} });

describe('app.config', () => {
  it('eklenti her zaman var, bayrak yok', () => {
    const c = build();
    expect(c.plugins).toContain(PLUGIN);
    expect(c.extra.notifyListener).toBeUndefined();
    expect(c.version).toBe('1.5.7');
    expect(c.android.versionCode).toBe(23);
  });
});

describe('JS tarafı', () => {
  const os = Platform.OS;
  afterEach(() => { Platform.OS = os; });
  beforeEach(() => jest.clearAllMocks());
  it('Android: her derlemede açık', () => {
    Platform.OS = 'android';
    expect(notifyCaptureEnabled()).toBe(true);
  });
  it('web: kart yok, uploader native çağırmaz', async () => {
    Platform.OS = 'web';
    const r = await render(<NotifyCaptureCard />);
    expect(r.toJSON()).toBeNull();
    await render(<NotifyUploader />);
    await uploadCapturedNotifications();
    expect(Native.drain).not.toHaveBeenCalled();
    expect(Native.setAllowedPackages).not.toHaveBeenCalled();
  });
});
