import Constants from 'expo-constants';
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

describe('app.config bayrağı', () => {
  const old = process.env.TPH_NOTIFY_LISTENER;
  afterEach(() => { if (old === undefined) delete process.env.TPH_NOTIFY_LISTENER; else process.env.TPH_NOTIFY_LISTENER = old; });
  it('kapalıyken eklenti yok', () => {
    delete process.env.TPH_NOTIFY_LISTENER;
    const c = build();
    expect(c.plugins).not.toContain(PLUGIN);
    expect(c.extra.notifyListener).toBe(false);
    expect(c.version).toBe('1.4.5');
    expect(c.android.versionCode).toBe(11);
  });
  it('açıkken eklenti var', () => {
    process.env.TPH_NOTIFY_LISTENER = '1';
    const c = build();
    expect(c.plugins).toContain(PLUGIN);
    expect(c.extra.notifyListener).toBe(true);
  });
});

describe('JS tarafı bayrak kapalı', () => {
  beforeEach(() => { (Constants as any).expoConfig = { extra: { notifyListener: false } }; jest.clearAllMocks(); });
  it('kart render etmez', async () => {
    const r = await render(<NotifyCaptureCard />);
    expect(r.toJSON()).toBeNull();
  });
  it('uploader native çağırmaz', async () => {
    await render(<NotifyUploader />);
    await uploadCapturedNotifications();
    expect(Native.drain).not.toHaveBeenCalled();
    expect(Native.setAllowedPackages).not.toHaveBeenCalled();
  });
});
