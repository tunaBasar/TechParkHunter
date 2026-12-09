/**
 * Uygulama içi tarayıcının gezinme kuralları. Saf fonksiyonlar (birim testli).
 *
 * Beyaz ekranın nedeni (1.1.0): LinkedIn girişten sonra uygulamaya geçmek için `intent://`,
 * `linkedin://` ya da `voyager://` adresine yönlendiren boş bir ara sayfa açıyor. react-native-webview
 * http(s) dışı adresi kendisi yüklemiyor (Android'de ERR_UNKNOWN_URL_SCHEME ya da Linking'e devrediyor),
 * gezinme iptal oluyor ve WebView o boş ara sayfada kalıyordu. Bir hata ya da "giriş tamam" sinyali
 * olmadığı için kullanıcı yalnızca beyaz sayfa görüyordu.
 * Çözüm: http(s) dışı şemalar sessizce engellenir; giriş algılanınca sayfa yerine "Bağlandı" ekranı
 * gösterilir; yükleme/HTTP hatasında anlaşılır durum ve "Yeniden yükle" çıkar.
 */

export type NavDecision = { allow: true } | { allow: false; reason: 'scheme' | 'app' };

const WEB_RE = /^https?:\/\//i;

/** WebView bu adrese gitsin mi? http(s), about:blank ve data/blob dışındaki her şey engellenir. */
export function decideNav(url: string): NavDecision {
  const u = (url || '').trim();
  if (WEB_RE.test(u)) {
    // Bazı siteler mağazaya ya da uygulamaya https ile yönlendirir.
    if (/^https?:\/\/(play\.google\.com\/store|apps\.apple\.com|itunes\.apple\.com)\//i.test(u)) return { allow: false, reason: 'app' };
    return { allow: true };
  }
  if (/^about:(blank|srcdoc)$/i.test(u) || /^(data|blob):/i.test(u)) return { allow: true };
  return { allow: false, reason: 'scheme' };
}

/** Sunucudaki LOGIN_MARKERS ile aynı: adres bunlardan birini içeriyorsa giriş sayfasındayız. */
export const LOGIN_MARKERS = ['/login', '/signin', '/uas/login', '/authwall', '/checkpoint', '/auth', '/giris', '/uyelik', 'accounts.google'];

export function isLoginUrl(url: string): boolean {
  const u = (url || '').toLowerCase();
  return LOGIN_MARKERS.some((m) => u.includes(m));
}

/** Telefonda oturum kontrolü: oturum isteyen sayfa. null: bu site için kontrol yok. */
export const PHONE_CHECK_URL: Record<string, string | null> = {
  linkedin: 'https://www.linkedin.com/feed/',
  indeed: 'https://tr.indeed.com/account/view',
  kariyernet: 'https://www.kariyer.net/tum-ozgecmisler',
  youthall: null,
};

/** "a.b.linkedin.com" -> "linkedin.com" (iki parçalı Türk alan adları dahil). */
export function baseDomain(host: string): string {
  const parts = host.toLowerCase().split('.').filter(Boolean);
  if (parts.length >= 3 && /^(com|net|org|gov|edu)$/.test(parts[parts.length - 2]) && parts[parts.length - 1].length === 2) {
    return parts.slice(-3).join('.');
  }
  // indeed: tr.indeed.com, secure.indeed.com, www.indeed.com tek aile
  return parts.slice(-2).join('.');
}

function hostOf(url: string): string {
  const m = /^https?:\/\/([^/?#:]+)/i.exec(url || '');
  return m ? m[1].toLowerCase() : '';
}

/**
 * Girişten sonra sayfa sitenin oturumlu bir adresine geçti mi? Site alanındaysa ve giriş/doğrulama
 * sayfasında değilsek giriş tamam sayılır. Doğrulama sayfaları (captcha, 2FA) /checkpoint altında
 * olduğundan beklemede kalır.
 */
export function looksLoggedIn(loginUrl: string, url: string): boolean {
  const h = hostOf(url);
  if (!h || !WEB_RE.test(url)) return false;
  if (baseDomain(h) !== baseDomain(hostOf(loginUrl))) return false;
  if (isLoginUrl(url)) return false;
  return true;
}

export type PhoneCheckResult = 'logged_in' | 'not_logged_in' | 'blocked' | 'unknown';

const BLOCK_TITLES = [
  'cloudflare',
  'security check',
  'security verification',
  'güvenlik doğrulaması',
  'bir dakika',
  'just a moment',
  'attention required',
  'ek doğrulama',
  'güvenlik kontrolü',
  'verify you are human',
];

/**
 * Doğrulama adresi: LinkedIn /checkpoint/challenge (güvenlik doğrulaması, 2FA), Cloudflare `__cf_chl`.
 * Oturum olabilir; "oturum yok" sayılmaz. LinkedIn giriş gönderimi /checkpoint/lg/login-submit giriş sayfasıdır.
 */
export function isChallengeUrl(url: string): boolean {
  const u = (url || '').toLowerCase();
  if (/__cf_chl|\/cdn-cgi\/challenge/.test(u)) return true;
  return u.includes('/checkpoint/') && !u.includes('/checkpoint/lg/') && !u.includes('/checkpoint/rm/');
}

export function isBlockTitle(title: string): boolean {
  const t = (title || '').toLowerCase();
  return BLOCK_TITLES.some((m) => t.includes(m));
}

/** Gizli WebView'ın son durumundan telefondaki oturumu çıkarır. */
export function phoneCheckResult(checkUrl: string, finalUrl: string, title: string): PhoneCheckResult {
  if (isBlockTitle(title) || isChallengeUrl(finalUrl)) return 'blocked';
  if (isLoginUrl(finalUrl)) return 'not_logged_in';
  if (looksLoggedIn(checkUrl, finalUrl)) return 'logged_in';
  return 'unknown';
}

/**
 * Sayfaya enjekte edilen betik: window.open ve target=_blank bağlantıları aynı sekmede açılır,
 * her yüklemede {ua, url, title, empty} bildirilir. Çerez okumaz.
 */
export const INJECT_NAV = `(function(){
  try {
    var post = function(o){ window.ReactNativeWebView && window.ReactNativeWebView.postMessage(JSON.stringify(o)); };
    if (!window.__tphNav) {
      window.__tphNav = true;
      var open0 = window.open;
      window.open = function(u){
        try { if (u && /^https?:/i.test(String(new URL(u, location.href)))) { location.assign(new URL(u, location.href).href); return window; } } catch(e) {}
        return null;
      };
      document.addEventListener('click', function(ev){
        var a = ev.target && ev.target.closest ? ev.target.closest('a[target]') : null;
        if (a && a.target !== '_self' && a.href && /^https?:/i.test(a.href)) { a.target = '_self'; }
      }, true);
      void open0;
    }
    var report = function(){
      var b = document.body;
      var empty = !b || ((b.innerText || '').trim().length === 0 && b.querySelectorAll('img,input,button,iframe,video,canvas').length === 0);
      post({ ua: navigator.userAgent, url: location.href, title: document.title || '', empty: empty });
    };
    report();
    setTimeout(report, 2500);
  } catch(e) {}
})(); true;`;

export type PageMsg = { ua?: string; url?: string; title?: string; empty?: boolean };

export function parsePageMsg(data: string): PageMsg | null {
  try {
    const m = JSON.parse(data) as Record<string, unknown>;
    if (!m || typeof m !== 'object') return null;
    return {
      ua: typeof m.ua === 'string' ? m.ua : undefined,
      url: typeof m.url === 'string' ? m.url : undefined,
      title: typeof m.title === 'string' ? m.title : undefined,
      empty: typeof m.empty === 'boolean' ? m.empty : undefined,
    };
  } catch {
    return null;
  }
}

/** Yükleme hatası metni (Android WebView hata kodları/açıklaması). */
export function loadErrorText(desc: string | undefined, status?: number): string {
  if (status && status >= 400) {
    if (status === 403 || status === 429) return `Site isteği reddetti (${status}). Biraz bekleyip yeniden yükle.`;
    if (status >= 500) return `Site şu an yanıt vermiyor (${status}).`;
    return `Sayfa açılamadı (${status}).`;
  }
  const d = (desc || '').toUpperCase();
  if (d.includes('INTERNET_DISCONNECTED') || d.includes('NAME_NOT_RESOLVED') || d.includes('ADDRESS_UNREACHABLE')) return 'İnternet bağlantısı yok ya da site bulunamadı.';
  if (d.includes('TIMED_OUT')) return 'Site zamanında yanıt vermedi.';
  if (d.includes('UNKNOWN_URL_SCHEME')) return 'Site uygulamaya geçmek istedi; sayfa tarayıcıda kaldı.';
  return 'Sayfa yüklenemedi.';
}

/**
 * Gizli oturum kontrolü (her site): login_url açılır, JS yönlendirmeleri bitsin diye beklenir; son adres,
 * başlık, görünür şifre alanı ve çıkış/hesap bağlantısı bildirilir.
 */
export const INJECT_PROBE = `(function(){
  try {
    if (window.__tphProbe) return; window.__tphProbe = true;
    var t0 = Date.now();
    var vis = function(e){ var r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    var any = function(sel){ return Array.prototype.some.call(document.querySelectorAll(sel), vis); };
    // Karar verdiren bir şey görünene ya da 9 sn dolana kadar her 700 ms bakar. Bu sırada sayfa
    // yönlendirirse (oturum canlıysa giriş sayfası başka yere gider) yeni belgede baştan başlar.
    var tick = function(){
      var pw = any('input[type=password]');
      var ch = !!document.querySelector('#challenge-form,.cf-turnstile,iframe[src*="challenges.cloudflare.com"],iframe[src*="hcaptcha.com"],iframe[src*="recaptcha"],#captcha-internal,form[action*="checkpoint/challenge"]');
      var out = !!document.querySelector('a[href*="logout" i],a[href*="signout" i],a[href*="sign-out" i],a[href*="cikis" i],a[href*="logoff" i],form[action*="logout" i],[data-testid*="logout" i]');
      var em = any('input[type=email],input[name*="email" i],input[autocomplete="username"]');
      var settled = Date.now() - t0 >= 9000;
      if (pw || ch || out || settled) {
        window.ReactNativeWebView.postMessage(JSON.stringify({ k: 'probe', url: location.href, title: document.title || '', password: pw && !ch, logout: out, challenge: ch, email: em && !ch, settled: settled }));
      } else setTimeout(tick, 700);
    };
    setTimeout(tick, 1500);
  } catch(e) {}
})(); true;`;

export type ProbeMsg = {
  url: string;
  title?: string;
  password?: boolean;
  logout?: boolean;
  challenge?: boolean;
  status?: number;
  /** Giriş sayfasında 9 sn beklendi, yönlendirme olmadı, görünür e-posta alanı var (Indeed e-posta önce formu). */
  email?: boolean;
  settled?: boolean;
  /** Bu yoklamada gezinilen adresler (yönlendirme zinciri). */
  navs?: string[];
};

/**
 * login_url açıldıktan sonraki durumdan telefondaki oturum: doğrulama sayfası -> blocked; görünür şifre
 * alanı -> oturum yok; giriş sayfasından uzaklaştırıldı ya da çıkış bağlantısı var -> oturum açık.
 */
/** Gezinilen adreslerden biri giriş/doğrulama dışı, aynı sitede ve giriş adresinden farklı mı? */
export function passedLoggedIn(loginUrl: string, navs: string[] | undefined): boolean {
  const strip = (u: string) => u.split(/[?#]/)[0].replace(/\/+$/, '').toLowerCase();
  return (navs ?? []).some((u) => strip(u) !== strip(loginUrl) && !isChallengeUrl(u) && looksLoggedIn(loginUrl, u));
}

export function probeResult(loginUrl: string, m: ProbeMsg): PhoneCheckResult {
  // Yanlış "oturum yok" üretmesin: doğrulama, sınırlama ve sunucu hatası oturum hakkında bilgi vermez.
  if (isBlockTitle(m.title ?? '') || m.challenge || isChallengeUrl(m.url) || (m.navs ?? []).some(isChallengeUrl)) return 'blocked';
  if (m.status === 429 || m.status === 999 || m.status === 403) return 'blocked';
  if (m.status && m.status >= 400) return 'unknown';
  const foreign = baseDomain(hostOf(m.url)) !== baseDomain(hostOf(loginUrl));
  if (foreign) return passedLoggedIn(loginUrl, m.navs) ? 'logged_in' : 'unknown';
  if (m.password) return 'not_logged_in';
  if (m.logout) return 'logged_in';
  // Giriş ekranının kullandığı kanıt: yönlendirme zincirinde sitenin oturumlu bir adresi göründüyse oturum açık.
  if (passedLoggedIn(loginUrl, m.navs)) return 'logged_in';

  const strip = (u: string) => u.split(/[?#]/)[0].replace(/\/+$/, '').toLowerCase();
  if (looksLoggedIn(loginUrl, m.url) && strip(m.url) !== strip(loginUrl)) return 'logged_in';
  // Aynı giriş sayfasında form yoksa (henüz çizilmemiş olabilir) karar verilmez.
  if (strip(m.url) !== strip(loginUrl) && isLoginUrl(m.url)) return 'not_logged_in';
  // Giriş sayfasında yeterince beklendi, yönlendirme yok, giriş formu görünüyor: oturum yok.
  if (m.settled && m.email && isLoginUrl(m.url)) return 'not_logged_in';
  return 'unknown';
}

/** Gizli sayfanın ham mesajından (null: zaman aşımı) yoklama sonucu. Zaman aşımı ve yükleme hatası: bilinmiyor. */
export function probeFromMessage(loginUrl: string, m: Record<string, unknown> | null): PhoneCheckResult {
  if (!m) return 'unknown';
  const status = typeof m.status === 'number' ? m.status : undefined;
  const navs = Array.isArray(m.navs) ? m.navs.filter((x): x is string => typeof x === 'string') : [];
  if (typeof m.url !== 'string') {
    if (status === 429 || status === 999) return 'blocked';
    // Zaman aşımı: yine de yönlendirme zinciri oturumu gösterebilir.
    return passedLoggedIn(loginUrl, navs) ? 'logged_in' : 'unknown';
  }
  return probeResult(loginUrl, {
    navs,
    email: m.email === true,
    settled: m.settled === true,
    url: m.url,
    title: typeof m.title === 'string' ? m.title : '',
    password: m.password === true,
    logout: m.logout === true,
    challenge: m.challenge === true,
    status,
  });
}
