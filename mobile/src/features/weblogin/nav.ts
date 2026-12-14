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

/** Oturum işareti: CSS seçici ya da katlanmış metin (foldTr ile). */
export type SessionMarker = { name: string; selector?: string; text?: string };
/** member_url olmayan sitede herkese açık sayfadaki oturum işaretleri (sunucu sites.py marker_check). */
export type MarkerCheck = { url: string; logged_out: SessionMarker[]; logged_in: SessionMarker[] };

/** Kontrol için site bilgisi: member_url ve marker_check yoksa oturum hep bilinmiyor. */
export type SessionSite = { login_url: string; member_url?: string | null; session_cookies?: string[]; marker_check?: MarkerCheck | null };

/** Sitede oturum kontrolü yapılabilir mi. */
export function canCheckSession(s: SessionSite): boolean {
  return !!s.member_url || !!s.marker_check?.url;
}

/** Kontrolde açılan sayfa. */
export function checkUrl(s: SessionSite): string | null {
  return s.member_url || s.marker_check?.url || null;
}

/** Türkçe karakterleri katlar, küçük harf, boşlukları teke indirir: "Giriş Yap" -> "giris yap". */
export function foldTr(t: string): string {
  return (t || '')
    .replace(/İ/g, 'i')
    .replace(/I/g, 'ı')
    .toLowerCase()
    .replace(/ı/g, 'i')
    .replace(/ş/g, 's')
    .replace(/ğ/g, 'g')
    .replace(/ü/g, 'u')
    .replace(/ö/g, 'o')
    .replace(/ç/g, 'c')
    .replace(/\u0307/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * Gizli oturum yoklaması (member_url ya da marker_check sayfası). Neden yeniden yazıldı (2026-12-14):
 * - injectedJavaScript Android'de sayfa yüklemesi BİTİNCE (onPageFinished) çalışır; izleyici ve reklam istekleri
 *   süren ağır SPA'larda (LinkedIn, Indeed, Techcareer) 25 sn içinde hiç çalışmayabiliyordu. Betik artık
 *   injectedJavaScriptBeforeContentLoaded ile de verilir ve DOMContentLoaded'da başlar (çift çalışma bayrakla engellenir).
 * - Eski betik yalnız şifre/doğrulama görünce ya da 9 sn sonra TEK mesaj yolluyordu; bu arada belge değişirse ya da
 *   zamanlayıcılar ekran dışı görünümde yavaşlarsa hiç mesaj gelmiyordu. Artık her 1,5 sn ara durum (interim)
 *   yollar; HiddenPage son ara durumu saklar ve zaman aşımında onu karara verir.
 * - Doğrulama yalnız GÖRÜNÜR ve etkileşimli öğe ise sayılır: görünmez reCAPTCHA (size=invisible), reCAPTCHA rozeti
 *   ve 0 boyutlu turnstile sayılmaz (Youthall üye sayfasındaki yanlış "doğrulama" buydu).
 */
export function probeScript(mc?: MarkerCheck | null): string {
  const cfg = mc ? JSON.stringify({ o: mc.logged_out, i: mc.logged_in }) : 'null';
  return `(function(){
  try {
    if (window.__tphProbe) return; window.__tphProbe = true;
    var C = ${cfg}; var t0 = Date.now(); var lastKey = null; var lastPost = 0; var done = false;
    var post = function(o){ window.ReactNativeWebView && window.ReactNativeWebView.postMessage(JSON.stringify(o)); };
    var vis = function(e){ var r = e.getBoundingClientRect(); if (!(r.width > 0 && r.height > 0)) return false; var s = getComputedStyle(e); return s.visibility !== 'hidden' && s.display !== 'none' && !(s.opacity !== '' && Number(s.opacity) === 0); };
    var big = function(e){ var r = e.getBoundingClientRect(); return vis(e) && r.width >= 30 && r.height >= 30 && r.bottom > 0 && r.right > 0 && r.top < (innerHeight || 780) * 3 && r.left < (innerWidth || 390); };
    var any = function(sel){ return Array.prototype.some.call(document.querySelectorAll(sel), vis); };
    var challenge = function(){
      if (document.querySelector('#challenge-form,#challenge-stage,#cf-challenge-running')) return true;
      return Array.prototype.some.call(document.querySelectorAll('iframe[src*="challenges.cloudflare.com"],iframe[src*="hcaptcha.com"],iframe[src*="recaptcha"],.cf-turnstile,#captcha-internal'), function(e){
        var src = String(e.getAttribute('src') || '');
        if (/size=invisible/i.test(src)) return false;
        if (e.closest && e.closest('.grecaptcha-badge')) return false;
        return big(e);
      });
    };
    var fold = function(t){ return String(t||'').replace(/İ/g,'i').replace(/I/g,'ı').toLowerCase().replace(/ı/g,'i').replace(/ş/g,'s').replace(/ğ/g,'g').replace(/ü/g,'u').replace(/ö/g,'o').replace(/ç/g,'c').replace(/\\u0307/g,'').replace(/\\s+/g,' ').trim(); };
    var hit = function(list, txt){ var out = []; (list || []).forEach(function(m){ var ok = false;
      try { if (m.selector && document.querySelector(m.selector)) ok = true; } catch(e) {}
      if (!ok && m.text && txt.indexOf(m.text) >= 0) ok = true;
      if (ok) out.push(m.name); }); return out; };
    var tick = function(){
      if (done) return;
      var el = Date.now() - t0;
      var ch = challenge();
      var pw = any('input[type=password]');
      var em = any('input[type=email],input[name*="email" i],input[autocomplete="username"]');
      var fm = em && Array.prototype.some.call(document.querySelectorAll('form'), function(f){
        if (!vis(f) || !f.querySelector('input[type=email],input[name*="email" i],input[autocomplete="username"]')) return false;
        if (!f.querySelector('button,input[type=submit]')) return false;
        return /giriş|oturum aç|log ?in|sign ?in/i.test(f.innerText || '');
      });
      var o = [], i = [];
      if (C) { var txt = fold(document.body ? document.body.innerText : ''); o = hit(C.o, txt); i = hit(C.i, txt); }
      var settled = el >= 9000;
      var key = o.join(',') + '|' + i.join(',');
      var fin = ch || settled || (C ? (el >= 3000 && (o.length || i.length) && key === lastKey) : pw);
      lastKey = key;
      var msg = { k: 'probe', url: location.href, title: document.title || '', password: pw && !ch, challenge: ch, email: em && !ch, form: !!fm && !ch, settled: settled || !!(C && fin), markers_out: o, markers_in: i };
      if (fin) { done = true; post(msg); return; }
      if (el >= 1500 && Date.now() - lastPost >= 1500) { lastPost = Date.now(); msg.interim = true; post(msg); }
      setTimeout(tick, 700);
    };
    var started = false; var start = function(){ if (started) return; started = true; setTimeout(tick, 500); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  } catch(e) {}
})(); true;`;
}

/** member_url yoklaması. */
export const INJECT_PROBE = probeScript(null);

/** marker_check yoklaması: bulunan işaret adlarını bildirir (sayfa metni gönderilmez). */
export function injectMarkers(mc: MarkerCheck): string {
  return probeScript(mc);
}

/** Gizli sayfada member_url açıldıktan sonraki durum. */
export type ProbeMsg = {
  url: string;
  title?: string;
  password?: boolean;
  challenge?: boolean;
  status?: number;
  /** Görünür e-posta/kullanıcı adı alanı. Tek başına oturum yok sayılmaz. */
  email?: boolean;
  /** Görünür giriş formu: e-posta alanı + gönder düğmesi + giriş sözcükleri. */
  form?: boolean;
  /** Sayfa 9 sn beklendi, form ya da doğrulama çıkmadı. */
  settled?: boolean;
  /** Gezinilen adresler (yönlendirme zinciri). */
  navs?: string[];
  /** Tanımlı oturum çerezlerinden biri var mı (yalnız ad kontrolü). undefined: kontrol yok. */
  cookie?: boolean;
  /** Ara durum: sayfa henüz yerleşmeden yollanan son durum (zaman aşımında karara girer). */
  interim?: boolean;
  /** marker_check: bulunan oturumsuz / oturumlu işaret adları. */
  markers_out?: string[];
  markers_in?: string[];
};

const strip = (u: string) => (u || '').split(/[?#]/)[0].replace(/\/+$/, '').toLowerCase();

/** Giriş yönlendirmesi: adreste giriş işareti ya da dönüş parametresi (ReturnUrl, session_redirect, continue, next). */
export function isLoginRedirect(url: string): boolean {
  if (isLoginUrl(url)) return true;
  return /[?&](returnurl|return_url|session_redirect|continue|next|redirect)=/i.test(url || '');
}

/** Kontrol sonucunun nedeni (metin: platforms/status checkResultText). */
export type CheckReason =
  | 'ok'
  | 'no_member'
  | 'timeout'
  | 'challenge'
  | 'http_error'
  | 'other_site'
  | 'redirect_login'
  | 'password'
  | 'login_form'
  | 'not_settled'
  | 'home_page'
  | 'no_cookie'
  | 'markers_out'
  | 'markers_mixed'
  | 'no_markers';

export type Verdict = { result: PhoneCheckResult; reason: CheckReason };

/**
 * Tek karar fonksiyonu (gizli kontrol ve giriş ekranı). "Bağlı" yalnız olumlu kanıtla: member_url açıldı, son
 * adres aynı sitede, giriş/doğrulama adresi değil, görünür şifre alanı ya da giriş formu yok, sayfa yerleşti ve
 * (tanımlıysa) oturum çerezi var. Üye sayfası oturumsuzken girişe yönlendirdiği doğrulandığı için tam adres eşitliği
 * aranmaz. Görünür e-posta alanı tek başına oturum yok sayılmaz.
 */
export function sessionVerdict(site: SessionSite, m: ProbeMsg | null): Verdict {
  const member = site.member_url;
  if (!member) return site.marker_check?.url ? markerVerdict(site.marker_check, m) : { result: 'unknown', reason: 'no_member' };
  if (!m) return { result: 'unknown', reason: 'timeout' };
  if (isBlockTitle(m.title ?? '') || m.challenge || isChallengeUrl(m.url) || (m.navs ?? []).some(isChallengeUrl)) return { result: 'blocked', reason: 'challenge' };
  if (m.status === 429 || m.status === 999 || m.status === 403) return { result: 'blocked', reason: 'challenge' };
  if (m.status && m.status >= 400) return { result: 'unknown', reason: 'http_error' };
  if (baseDomain(hostOf(m.url)) !== baseDomain(hostOf(member))) return { result: 'unknown', reason: 'other_site' };
  if (isLoginRedirect(m.url) || strip(m.url) === strip(site.login_url)) return { result: 'not_logged_in', reason: 'redirect_login' };
  if (m.password) return { result: 'not_logged_in', reason: 'password' };
  if (m.form) return { result: 'not_logged_in', reason: 'login_form' };
  // Ara durumda (zaman aşımına kadar yerleşmeyen sayfa) üye alanında olmak ve giriş formu olmaması yeterli.
  const lastNav = (m.navs ?? [])[(m.navs ?? []).length - 1];
  if (lastNav && isLoginRedirect(lastNav) && baseDomain(hostOf(lastNav)) === baseDomain(hostOf(member))) return { result: 'not_logged_in', reason: 'redirect_login' };
  if (!m.settled && !m.interim) return { result: 'unknown', reason: 'not_settled' };
  // Ana sayfa (dil öneki dahil) herkese açıktır: üye sayfasından oraya dönmek kanıt değil.
  if (/^https?:\/\/[^/?#]+(\/[a-z]{2}(-[a-z]{2})?)?\/?([?#]|$)/i.test(m.url)) return { result: 'unknown', reason: 'home_page' };
  if ((site.session_cookies ?? []).length && m.cookie !== true) return { result: m.cookie === false ? 'not_logged_in' : 'unknown', reason: 'no_cookie' };
  return { result: 'logged_in', reason: 'ok' };
}

/**
 * İşaret kararı (member_url olmayan site): oturumlu işaret var ve oturumsuz yok -> açık; oturumsuz var ve oturumlu
 * yok -> yok; ikisi birden ya da hiçbiri -> bilinmiyor. Doğrulama ve giriş yönlendirmesi önce gelir.
 */
export function markerVerdict(mc: MarkerCheck, m: ProbeMsg | null): Verdict {
  if (!m) return { result: 'unknown', reason: 'timeout' };
  if (isBlockTitle(m.title ?? '') || m.challenge || isChallengeUrl(m.url) || (m.navs ?? []).some(isChallengeUrl)) return { result: 'blocked', reason: 'challenge' };
  if (m.status === 429 || m.status === 999 || m.status === 403) return { result: 'blocked', reason: 'challenge' };
  if (m.status && m.status >= 400) return { result: 'unknown', reason: 'http_error' };
  if (baseDomain(hostOf(m.url)) !== baseDomain(hostOf(mc.url))) return { result: 'unknown', reason: 'other_site' };
  if (isLoginRedirect(m.url)) return { result: 'not_logged_in', reason: 'redirect_login' };
  const inn = (m.markers_in ?? []).length > 0;
  const out = (m.markers_out ?? []).length > 0;
  if (inn && out) return { result: 'unknown', reason: 'markers_mixed' };
  if (inn) return { result: 'logged_in', reason: 'ok' };
  if (out) return { result: 'not_logged_in', reason: 'markers_out' };
  return { result: 'unknown', reason: m.settled ? 'no_markers' : 'not_settled' };
}

export function sessionDecision(site: SessionSite, m: ProbeMsg | null): PhoneCheckResult {
  return sessionVerdict(site, m).result;
}

const names = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string').slice(0, 20) : []);

/** Ham mesajı ProbeMsg'e çevirir; url yoksa (zaman aşımı, yükleme hatası) null. */
export function toProbeMsg(m: Record<string, unknown> | null, cookie?: boolean): ProbeMsg | null {
  if (!m || typeof m.url !== 'string') return null;
  return {
    navs: Array.isArray(m.navs) ? m.navs.filter((x): x is string => typeof x === 'string') : [],
    url: m.url,
    title: typeof m.title === 'string' ? m.title : '',
    password: m.password === true,
    challenge: m.challenge === true,
    email: m.email === true,
    form: m.form === true,
    settled: m.settled === true,
    interim: m.interim === true,
    status: typeof m.status === 'number' ? m.status : undefined,
    cookie,
    markers_out: names(m.markers_out),
    markers_in: names(m.markers_in),
  };
}

/** Gizli sayfanın ham mesajından (null: zaman aşımı) sonuç ve neden. Zaman aşımı ve yükleme hatası: bilinmiyor. */
export function probeVerdict(site: SessionSite, m: Record<string, unknown> | null, cookie?: boolean): Verdict {
  if (!site.member_url) return site.marker_check?.url ? markerVerdict(site.marker_check, toProbeMsg(m, cookie)) : { result: 'unknown', reason: 'no_member' };
  if (!m) return { result: 'unknown', reason: 'timeout' };
  const status = typeof m.status === 'number' ? m.status : undefined;
  const navs = Array.isArray(m.navs) ? m.navs.filter((x): x is string => typeof x === 'string') : [];
  if (typeof m.url !== 'string') {
    if (status === 429 || status === 999) return { result: 'blocked', reason: 'challenge' };
    if (navs.some(isChallengeUrl)) return { result: 'blocked', reason: 'challenge' };
    // Zaman aşımı: yönlendirme zinciri giriş sayfasına gittiyse oturum yok, aksi bilinmiyor.
    const member = site.member_url;
    if (navs.some((u) => isLoginRedirect(u) && baseDomain(hostOf(u)) === baseDomain(hostOf(member)))) return { result: 'not_logged_in', reason: 'redirect_login' };
    return { result: 'unknown', reason: m.timeout === true || !status ? 'timeout' : 'http_error' };
  }
  return sessionVerdict(site, toProbeMsg(m, cookie));
}

export function probeFromMessage(site: SessionSite, m: Record<string, unknown> | null, cookie?: boolean): PhoneCheckResult {
  return probeVerdict(site, m, cookie).result;
}
