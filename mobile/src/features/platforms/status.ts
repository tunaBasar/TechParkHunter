/** Platformlar ekranı metinleri. Saf fonksiyonlar (birim testli). */
import type { CheckReason, LiveSite, SiteStatus } from '@/api/schemas';
import type { CheckReason as PhoneReason, PhoneCheckResult } from '@/features/weblogin/nav';
import { canSendCookies } from '@/features/weblogin/cookies';
import { fmtDateTime } from '@/lib/format';

export type Tone = 'ok' | 'warn' | 'err' | 'info';

export const REASON_TEXT: Record<CheckReason, string> = {
  verified: 'Bağlı',
  not_logged_in: 'Oturum açık değil, yeniden bağlan',
  blocked: 'Site sunucuyu engelliyor',
  error: 'Kontrol sırasında hata, yeniden dene',
  no_check: 'Bu site için kontrol yok',
  rate_limited: 'Site sunucuyu geçici sınırladı, 24 saat sonra yeniden denenir',
};

const REASON_TONE: Record<CheckReason, Tone> = { verified: 'ok', not_logged_in: 'warn', blocked: 'err', error: 'warn', no_check: 'info', rate_limited: 'warn' };

export const NEEDS_RECONNECT_TEXT = 'Sunucudaki oturum kopmuş, yeniden bağlan';

export const PHONE_ONLY_TEXT = 'Uygulamada oturum açık';

/** Platformlar'da bir kez gösterilir. */
export const SESSION_NOTE = 'Oturum bu uygulamanın içindeki tarayıcıda tutulur, sitenin uygulaması gerekmez.';

/** Giriş ekranında kanıt yoksa. */
export const NOT_VERIFIED_TEXT = 'Oturum doğrulanamadı. Giriş yaptıysan birkaç saniye sonra yeniden dene.';
/** Giriş ekranında kontrol sonucunun nedeni. */
const CHECK_RESULT_TEXT: Record<PhoneReason, string> = {
  ok: PHONE_ONLY_TEXT,
  no_member: 'Bu sitede oturum kontrol edilemiyor',
  timeout: 'Sayfa 25 sn içinde açılmadı',
  challenge: 'Site doğrulama istiyor',
  http_error: 'Site hata verdi',
  other_site: 'Üye sayfası başka bir siteye yönlendi',
  redirect_login: 'Üye sayfası giriş sayfasına yönlendi',
  password: 'Sayfada şifre alanı var',
  login_form: 'Sayfada giriş formu var',
  not_settled: 'Sayfa yerleşmedi',
  home_page: 'Üye sayfası ana sayfaya yönlendi',
  no_cookie: 'Oturum çerezi yok',
  markers_out: 'Sayfada giriş düğmesi var',
  markers_mixed: 'Oturum işaretleri çelişkili',
  no_markers: 'Oturum işareti bulunamadı',
};

export function checkResultText(r: PhoneReason): string {
  return CHECK_RESULT_TEXT[r];
}

export const NO_MEMBER_TEXT = 'Bu sitede oturum kontrol edilemiyor. Durum bilinmiyor olarak kalır.';

/** Sunucu satırı. Sunucuya erişemeyen sitede (Indeed) çerez gönderilmez, sunucu durumu gösterilmez. */
export function serverLine(
  site: Pick<LiveSite, 'server_reachable'> & { check?: LiveSite['check']; site?: string; store_cookies?: boolean },
  st: SiteStatus | undefined,
): { tone: Tone; text: string } | null {
  if (!canSendCookies({ site: site.site ?? '', server_reachable: site.server_reachable, store_cookies: site.store_cookies })) return null;
  // Sunucu kontrolü olmayan sitede durum telefonda belirlenir.
  if (site.check === 'none') return st?.cookies_present ? { tone: 'info', text: 'Çerezler sunucuda, oturum telefonda kontrol edilir' } : { tone: 'info', text: 'Oturum telefonda kontrol edilir' };
  if (!st || (!st.cookies_present && !st.last_check)) return { tone: 'info', text: 'Sunucuda oturum yok, bağlan' };
  if (st.last_check?.reason === 'rate_limited') return { tone: 'warn', text: REASON_TEXT.rate_limited };
  if (st.needs_reconnect) return { tone: 'warn', text: NEEDS_RECONNECT_TEXT };
  if (!st.last_check) return { tone: 'info', text: 'Çerezler sunucuda, kontrol edilmedi' };
  return { tone: REASON_TONE[st.last_check.reason], text: REASON_TEXT[st.last_check.reason] };
}

export function phoneLine(_site: Pick<LiveSite, 'server_reachable'>, r: PhoneCheckResult | 'checking' | 'none' | undefined): { tone: Tone; text: string } {
  switch (r) {
    case 'logged_in':
      return { tone: 'ok', text: PHONE_ONLY_TEXT };
    case 'not_logged_in':
      return { tone: 'warn', text: 'Uygulamada oturum yok' };
    case 'blocked':
      return { tone: 'warn', text: 'Site doğrulama istiyor' };
    case 'checking':
      return { tone: 'info', text: 'Oturum kontrol ediliyor' };
    case 'none':
    default:
      return { tone: 'info', text: 'Oturum bilinmiyor' };
  }
}

/** Uygulama içi girişten sonra sunucu sonucu (POST /api/live/cookies). */
export function cookieResultText(loggedIn: boolean | null, reason?: string | null): { tone: Tone; text: string } {
  if (loggedIn === true) return { tone: 'ok', text: 'Sunucuda da bağlı.' };
  if (reason && reason in REASON_TEXT) {
    const r = reason as CheckReason;
    return { tone: REASON_TONE[r], text: `Sunucu: ${REASON_TEXT[r].toLowerCase()}.` };
  }
  if (loggedIn === false) return { tone: 'warn', text: 'Sunucu: oturum açık değil, yeniden bağlan.' };
  return { tone: 'warn', text: 'Sunucu kontrolü tamamlanamadı. Yeniden dene.' };
}

export type ConnectButton = { primary: boolean; title: string };

/**
 * Bağlan düğmesi yalnız telefonda oturum gerçekten yoksa birincil. Bilinmiyor, doğrulama ve kontrol sürerken
 * ikincil kalır; kullanıcı gereksiz yere yeniden giriş yapmaya yönlendirilmez.
 */
export function connectButton(phone: PhoneCheckResult | 'checking' | 'none' | undefined, serverVerified: boolean, phoneSupported = true): ConnectButton {
  if (phone === 'logged_in' || serverVerified) return { primary: false, title: 'Yeniden bağlan' };
  if (phone === 'not_logged_in') return { primary: true, title: 'Bağlan' };
  if (phone === 'blocked') return { primary: false, title: 'Aç ve doğrula' };
  // Telefon yoklaması olmayan hedefte (web) eski davranış.
  if (!phoneSupported) return { primary: true, title: 'Bağlan' };
  return { primary: false, title: 'Bağlan' };
}

/** Telefondaki son kontrol satırı: kontrol sürüyorsa söyler, yoksa son kesin sonucun saati. */
export function lastCheckText(at: number | null | undefined, checking: boolean): string | null {
  if (checking && at) return `Yeniden kontrol ediliyor, son kontrol: ${fmtDateTime(at)}`;
  if (at) return `Son kontrol: ${fmtDateTime(at)}`;
  return null;
}
