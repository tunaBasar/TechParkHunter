import { describe, expect, it, jest } from '@jest/globals';
import { sessionDecision, sessionVerdict } from '../nav';
import { checkSessionDetail, singleFlight } from '../session';
import { checkResultText } from '@/features/platforms/status';

// "Girişi tamamladım" çalışmıyor (2026-12-14 16:05): dört kusur.
const TT = { site: 'toptalent', login_url: 'https://toptalent.co/', member_url: 'https://toptalent.co/basvurularim' };
const YH = { login_url: 'https://youthall.com/tr/login/', member_url: 'https://youthall.com/tr/youth/applications/' };

describe('1. uçuşta kontrol varken basış', () => {
  it('düğme uçuştaki kontrole katılır ve aynı sonucu alır', async () => {
    const flight = singleFlight<string>();
    let release: (v: string) => void = () => {};
    const work = jest.fn(() => new Promise<string>((r) => { release = r; }));
    const auto = flight.run(work);
    const press = flight.run(work);
    expect(flight.busy()).toBe(true);
    release('logged_in');
    expect(await press).toBe('logged_in');
    expect(await auto).toBe('logged_in');
    expect(work).toHaveBeenCalledTimes(1);
    expect(flight.busy()).toBe(false);
    // Bitince yeni basış yeni kontrol başlatır.
    await flight.run(async () => 'x');
    expect(work).toHaveBeenCalledTimes(1);
  });
});

describe('2. üye sayfası adres eşitliği aranmaz', () => {
  it('dil önekli, sorgulu ya da başka üye yoluna geçmiş son adres oturum açık', () => {
    expect(sessionDecision(YH, { url: 'https://youthall.com/en/youth/applications/', settled: true })).toBe('logged_in');
    expect(sessionDecision(TT, { url: 'https://toptalent.co/basvurularim?tab=1', settled: true })).toBe('logged_in');
    expect(sessionDecision(TT, { url: 'https://www.toptalent.co/profil', settled: true })).toBe('logged_in');
  });
  it('yerleşmemiş sayfa, giriş adresi ve başka site kanıt değil', () => {
    expect(sessionDecision(TT, { url: 'https://toptalent.co/profil', settled: false })).toBe('unknown');
    expect(sessionDecision(TT, { url: 'https://toptalent.co/', settled: true })).toBe('not_logged_in');
    expect(sessionDecision(TT, { url: 'https://example.com/x', settled: true })).toBe('unknown');
    // Ana sayfaya dönmek kanıt değil.
    expect(sessionVerdict(YH, { url: 'https://www.youthall.com/tr/', settled: true })).toEqual({ result: 'unknown', reason: 'home_page' });
  });
});

describe('3. e-posta alanı tek başına oturum yok değil', () => {
  it('profil sayfasında e-posta alanı varken oturum açık', () => {
    expect(sessionDecision(TT, { url: TT.member_url, email: true, settled: true })).toBe('logged_in');
  });
  it('şifre alanı ya da giriş formu varken oturum yok', () => {
    expect(sessionDecision(TT, { url: TT.member_url, password: true, settled: true })).toBe('not_logged_in');
    expect(sessionDecision(TT, { url: TT.member_url, email: true, form: true, settled: true })).toBe('not_logged_in');
  });
});

describe('4. sonuç nedeni söyler', () => {
  it('neden kodları ve metinleri', () => {
    expect(sessionVerdict(TT, { url: 'https://toptalent.co/Home/Index?ReturnUrl=%2Fb', settled: true }).reason).toBe('redirect_login');
    expect(sessionVerdict(TT, { url: TT.member_url, form: true, email: true, settled: true }).reason).toBe('login_form');
    expect(sessionVerdict(TT, null).reason).toBe('timeout');
    expect(sessionVerdict(TT, { url: TT.member_url, challenge: true }).reason).toBe('challenge');
    expect(checkResultText('redirect_login')).toBe('Üye sayfası giriş sayfasına yönlendi');
    expect(checkResultText('login_form')).toBe('Sayfada giriş formu var');
    expect(checkResultText('timeout')).toBe('Sayfa 25 sn içinde açılmadı');
    expect(checkResultText('challenge')).toBe('Site doğrulama istiyor');
  });
  it('ayrıntılı kontrol özeti çerez değeri ve sorgu taşımaz', async () => {
    const load = async () => ({ url: 'https://toptalent.co/tr/profil?token=GIZLI', email: true, settled: true });
    const d = await checkSessionDetail({ ...TT, cookie_urls: [] }, load, () => true, async () => undefined);
    expect(d.result).toBe('logged_in');
    expect(d.log).toEqual({ site: 'toptalent', result: 'logged_in', reason: 'ok', final_host: 'toptalent.co', final_path: '/tr/profil',
      flags: { password: null, email: true, form: null, challenge: null, settled: true, cookie: null } });
    expect(JSON.stringify(d.log)).not.toContain('GIZLI');
  });
});
