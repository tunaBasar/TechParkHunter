import { fireEvent, render, screen } from '@testing-library/react-native';
import { ThemeProvider } from '@/theme';
import { CompanyLogo, initials, logoUrl, tintFor } from '@/ui/CompanyLogo';

test('baş harf: en çok iki kelime, büyük harf', () => {
  expect(initials('deniz yazılım a.ş.')).toBe('DY');
  expect(initials('ışık')).toBe('I');
  expect(initials('')).toBe('?');
});

test('renk firma adından kararlı', () => {
  expect(tintFor('ACME')).toEqual(tintFor(' acme '));
});

test('domain yoksa baş harf kutusu', async () => {
  await render(<ThemeProvider><CompanyLogo company="Deniz Yazılım" /></ThemeProvider>);
  expect(screen.getByText('DY')).toBeTruthy();
  expect(screen.queryByTestId('company-logo-img')).toBeNull();
});

test('domain varsa logo, yüklenemezse baş harf', async () => {
  await render(<ThemeProvider><CompanyLogo company="ACME" domain="acme.example.com" /></ThemeProvider>);
  const img = screen.getByTestId('company-logo-img');
  expect(img.props.source.uri).toBe(logoUrl('acme.example.com'));
  expect(img.props.source.uri).toContain('/api/logo?domain=acme.example.com');
  await fireEvent(img, 'error');
  expect(screen.getByText('A')).toBeTruthy();
});

describe('web', () => {
  const RN = require('react-native');
  const { _webLogoCache, acquireWebLogo, releaseWebLogo } = require('@/ui/CompanyLogo');
  const client = require('@/api/client');
  let os: string;
  beforeEach(() => {
    os = RN.Platform.OS;
    RN.Platform.OS = 'web';
    _webLogoCache.clear();
    client.configure({ server: 'https://srv.example.com', token: 'tkn' });
    (global as any).URL.createObjectURL = jest.fn(() => 'blob:logo');
    (global as any).URL.revokeObjectURL = jest.fn();
  });
  afterEach(() => {
    RN.Platform.OS = os;
    client.configure({ server: '', token: null });
  });
  const ok = () => Promise.resolve({ ok: true, headers: { get: () => 'image/png' }, blob: () => Promise.resolve({}) });

  test('fetch başlıkla, aynı domain tek istek, son kullanan bırakınca revoke', async () => {
    const f = jest.fn((..._a: unknown[]) => ok());
    (global as any).fetch = f;
    const [a, b] = await Promise.all([acquireWebLogo('acme.com'), acquireWebLogo('acme.com')]);
    expect(a).toBe('blob:logo');
    expect(b).toBe('blob:logo');
    expect(f).toHaveBeenCalledTimes(1);
    expect((f.mock.calls[0] as any)[0]).toBe('https://srv.example.com/api/logo?domain=acme.com');
    expect((f.mock.calls[0] as any)[1].headers).toEqual({ Authorization: 'Bearer tkn' });
    releaseWebLogo('acme.com');
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    releaseWebLogo('acme.com');
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:logo');
  });

  test('bileşen blob URL gösterir', async () => {
    (global as any).fetch = jest.fn(ok);
    await render(<ThemeProvider><CompanyLogo company="ACME" domain="acme.com" /></ThemeProvider>);
    expect((await screen.findByTestId('company-logo-img')).props.source).toEqual({ uri: 'blob:logo' });
  });

  test('404 ya da görsel olmayan yanıtta baş harf', async () => {
    (global as any).fetch = jest.fn(() => Promise.resolve({ ok: true, headers: { get: () => 'text/html' }, blob: () => Promise.resolve({}) }));
    await render(<ThemeProvider><CompanyLogo company="Deniz Yazılım" domain="deniz.example.com" /></ThemeProvider>);
    expect(await screen.findByText('DY')).toBeTruthy();
    (global as any).fetch = jest.fn(() => Promise.resolve({ ok: false, status: 404, headers: { get: () => 'image/png' } }));
    await render(<ThemeProvider><CompanyLogo company="Örnek" domain="ornek.example.com" /></ThemeProvider>);
    expect(await screen.findByText('Ö')).toBeTruthy();
  });

  test('ağ hatasında baş harf', async () => {
    (global as any).fetch = jest.fn(() => Promise.reject(new Error('x')));
    await render(<ThemeProvider><CompanyLogo company="ACME" domain="acme.com" /></ThemeProvider>);
    expect(await screen.findByText('A')).toBeTruthy();
  });
});
