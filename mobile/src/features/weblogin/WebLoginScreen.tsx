/**
 * Uygulama içi giriş (Android): site giriş sayfası yerel WebView'da açılır, kullanıcı normal
 * giriş yapar (Android otomatik doldurma çalışır), "Girişi tamamladım" ile sitenin cookie_urls
 * adreslerindeki çerezler (HttpOnly dahil) okunup POST /api/live/cookies ile sunucu tarayıcısına
 * aktarılır. Çerez değerleri loglanmaz, state'e/önbelleğe/diske yazılmaz.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { BackHandler, Platform, View } from 'react-native';
import { WebView as RNWebView, type WebViewNavigation, type WebViewMessageEvent } from 'react-native-webview';
import type { AndroidWebViewProps } from 'react-native-webview/lib/WebViewTypes';
import { Stack as RouterStack, router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { LiveSite } from '@/api/schemas';
import { Button, Empty, Loading, Notice, Row, Txt } from '@/ui';
import { space, useTheme } from '@/theme';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { buildCookiePayload, canSendCookies } from './cookies';
import { INJECT_NAV, canCheckSession, checkUrl, decideNav, isLoginRedirect, loadErrorText, parsePageMsg } from './nav';
import { checkSessionDetail, singleFlight, type CheckDetail } from './session';
import { postCheckLog } from './checklog';
import { useHiddenPage } from '@/features/phonecollect/HiddenPage';
import { NOT_VERIFIED_TEXT, NO_MEMBER_TEXT, PHONE_ONLY_TEXT, checkResultText, cookieResultText } from '@/features/platforms/status';
import { clearAllCookies, clearSiteCookies, cookiesSupported, flushCookies, readCookies } from './nativeCookies';

// WebViewProps (iOS & Android & Windows kesişimi) TS 6 ile `never`e indirgeniyor; yalnızca
// Android kullanıldığı için Android prop tipleriyle sarılır.
type WVRef = { goBack: () => void; reload: () => void; stopLoading: () => void };
const WebView = RNWebView as unknown as React.ComponentType<AndroidWebViewProps & { ref?: React.Ref<WVRef> }>;

export const GOOGLE_NOTE =
  "Google ya da Apple ile giriş burada çalışmaz. Sitede 'şifremi unuttum' ile şifre belirle.";

type Phase =
  | { k: 'idle' }
  | { k: 'sending' }
  | { k: 'done'; kind: 'ok' | 'warn' | 'info' | 'err'; text: string }
  | { k: 'busy' }
  | { k: 'error'; text: string };

/** Kullanıcı arayüzü metni; çerez değeri içermez. */
function errorText(e: unknown): Phase {
  if (e instanceof ApiError) {
    if (e.status === 409) return { k: 'busy' };
    if (e.status === 404) return { k: 'error', text: 'Sunucu uygulama içi girişi desteklemiyor.' };
    if (e.status === 400) return { k: 'error', text: `Sunucu çerezleri kabul etmedi: ${e.message}` };
    return { k: 'error', text: e.message };
  }
  return { k: 'error', text: 'Çerezler okunamadı ya da gönderilemedi.' };
}

export default function WebLoginScreen({ site, verify = false }: { site: string; verify?: boolean }) {
  const sites = useQuery({ queryKey: ['live-sites'], queryFn: api.live.sites, retry: false, staleTime: 60_000 });
  if (!cookiesSupported || Platform.OS === 'web') {
    return (
      <Centered>
        <Empty icon="phone-portrait-outline" title="Yalnız telefonda" />
      </Centered>
    );
  }
  if (sites.isLoading) return <Centered><Loading rows={2} /></Centered>;
  if (sites.isError) {
    const missing = sites.error instanceof ApiError && sites.error.status === 404;
    return (
      <Centered>
        <Empty
          icon="cloud-offline-outline"
          title={missing ? 'Sunucu bu özelliği desteklemiyor' : 'Site listesi alınamadı'}
          action={
            <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
              {!missing ? <Button title="Tekrar dene" icon="refresh" onPress={() => sites.refetch()} /> : null}
            </View>
          }
        >
          {missing ? null : (sites.error as Error).message}
        </Empty>
      </Centered>
    );
  }
  const s = sites.data?.find((x) => x.site === site);
  if (!s) {
    return (
      <Centered>
        <Empty icon="help-circle-outline" title="Bu site için uygulama içi giriş yok" />
      </Centered>
    );
  }
  return <WebLogin s={s} verify={verify} />;
}

function Centered({ children }: { children: React.ReactNode }) {
  const { c } = useTheme();
  return <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>{children}</View>;
}

function WebLogin({ s, verify }: { s: LiveSite; verify: boolean }) {
  const { c } = useTheme();
  const qc = useQueryClient();
  const insets = useSafeAreaInsets();
  const web = useRef<WVRef>(null);
  const canBack = useRef(false);
  const ua = useRef<string | null>(null);
  const [phase, setPhase] = useState<Phase>({ k: 'idle' });
  const [connected, setConnected] = useState(false);
  const [loadErr, setLoadErr] = useState('');
  const [blank, setBlank] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [webKey, setWebKey] = useState(0);
  const [cleared, setCleared] = useState<'' | 'site' | 'partial' | 'all'>('');
  const [noteOpen, setNoteOpen] = useState(true);
  const [checking, setChecking] = useState(false);
  const [checkMsg, setCheckMsg] = useState('');
  const hidden = useHiddenPage();
  // Aynı anda tek kontrol; basış uçuştaki kontrole katılır.
  const flight = useRef(singleFlight<CheckDetail>()).current;
  // Doğrulama istendiyse üye sayfası açılır: kullanıcı doğrulamayı görür.
  const startUrl = verify ? (checkUrl(s) ?? s.login_url) : s.login_url;
  const urls = s.cookie_urls.length ? s.cookie_urls : [new URL(s.login_url).origin];
  const title = s.label || s.site;

  // Donanım geri tuşu önce WebView geçmişinde geri gider.
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (!connected && canBack.current) {
        web.current?.goBack();
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [connected]);

  const submit = useCallback(async () => {
    setPhase({ k: 'sending' });
    setCleared('');
    try {
      // Yük yalnızca bu fonksiyonun yerel değişkenlerinde yaşar.
      const payload = buildCookiePayload(s.site, await readCookies(urls), ua.current);
      if (!payload.cookies.length) {
        setPhase({ k: 'error', text: 'Çerez yok. Önce sayfada giriş yap.' });
        return;
      }
      const r = await api.live.cookies(payload);
      const t = cookieResultText(r.logged_in, r.reason);
      setPhase({ k: 'done', kind: t.tone, text: t.text });
      void qc.invalidateQueries({ queryKey: ['live-status'] });
    } catch (e) {
      setPhase(errorText(e));
    }
    // urls her render'da aynı içerik; s değişmedikçe yeterli
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s]);

  /** Olumlu kanıt geldi: sayfa yerine "oturum açık" ekranı. Sunucuya erişemeyen sitede çerez gönderilmez. */
  const onConnected = useCallback(() => {
    if (connected) return;
    setConnected(true);
    web.current?.stopLoading();
    // Oturum çerezleri hemen diske: güncelleme ya da süreç kapanması yeni girişi silmesin.
    void flushCookies();
    void qc.invalidateQueries({ queryKey: ['phone-check', s.site] });
    if (canSendCookies(s)) void submit();
  }, [connected, qc, s, submit]);

  /**
   * Oturum kontrolü (Platformlar ile aynı karar): üye sayfası gizli sayfada açılır. Yalnız olumlu kanıtta bağlanır.
   * manual: kullanıcı "Girişi tamamladım"a bastı; uçuşta kontrol varsa ona katılır, sonuç ve nedeni her zaman söylenir.
   */
  const check = useCallback(
    async (manual: boolean) => {
      if (connected) return;
      if (!canCheckSession(s)) {
        if (manual) setCheckMsg(NO_MEMBER_TEXT);
        return;
      }
      if (!manual && flight.busy()) return;
      if (manual) {
        setChecking(true);
        setCheckMsg('');
      }
      try {
        const d = await flight.run(async () => {
          await flushCookies();
          const r = await checkSessionDetail(s, hidden.load, hidden.alive);
          postCheckLog(s.site, r);
          return r;
        });
        if (d.result === 'logged_in') {
          setCheckMsg('');
          onConnected();
        } else if (manual) {
          setCheckMsg(
            d.result === 'blocked'
              ? 'Site doğrulama istiyor. Doğrulamayı bu sayfada tamamla.'
              : `${checkResultText(d.reason)}. ${NOT_VERIFIED_TEXT}`,
          );
        }
      } catch {
        if (manual) setCheckMsg(NOT_VERIFIED_TEXT);
      } finally {
        if (manual) setChecking(false);
      }
    },
    [connected, s, flight, hidden.load, hidden.alive, onConnected],
  );

  const reload = () => {
    setLoadErr('');
    setBlank(false);
    // Hata sayfasında reload() eski adrese dönmeyebilir; WebView yeniden kurulur.
    setWebKey((k) => k + 1);
  };

  const clearSite = async () => {
    const left = await clearSiteCookies(urls).catch(() => -1);
    setCleared(left === 0 ? 'site' : 'partial');
  };
  const clearAll = async () => {
    await clearAllCookies().catch(() => {});
    setCleared('all');
    setConnected(false);
    reload();
  };

  if (connected) {
    return (
      <View style={{ flex: 1, backgroundColor: c.bg, padding: space.lg, paddingBottom: Math.max(insets.bottom, space.lg), gap: space.md, justifyContent: 'center' }}>
        <RouterStack.Screen options={{ title: `${title}, oturum açık` }} />
        <Empty icon="checkmark-circle-outline" title={PHONE_ONLY_TEXT}>
          {canSendCookies(s) ? 'Çerezler sunucuya aktarılıyor' : 'Oturum bu uygulamanın içindeki tarayıcıda tutulur.'}
        </Empty>
        {canSendCookies(s) ? (
          phase.k === 'sending' ? (
            <Loading rows={1} />
          ) : phase.k === 'done' ? (
            <Notice kind={phase.kind} action={phase.kind !== 'ok' ? <Button small title="Yeniden dene" icon="refresh" onPress={submit} /> : undefined}>
              {phase.text}
            </Notice>
          ) : phase.k === 'busy' ? (
            <Notice kind="warn" action={<Button small title="Yeniden dene" icon="refresh" onPress={submit} />}>
              Sunucu tarayıcısı meşgul. Biraz sonra yeniden dene.
            </Notice>
          ) : phase.k === 'error' ? (
            <Notice kind="err" action={<Button small title="Yeniden dene" icon="refresh" onPress={submit} />}>{phase.text}</Notice>
          ) : null
        ) : null}
        {cleared ? (
          <Notice kind={cleared === 'partial' ? 'warn' : 'ok'} action={cleared === 'partial' ? <Button small title="Tüm uygulama içi çerezleri sil" onPress={clearAll} /> : undefined}>
            {cleared === 'site' ? 'Bu sitenin çerezleri telefondan silindi.' : cleared === 'all' ? 'Uygulama içi tarayıcının tüm çerezleri silindi.' : 'Bazı çerezler silinemedi.'}
          </Notice>
        ) : null}
        <Button kind="primary" icon="checkmark-done" title="Bitti" onPress={() => router.back()} testID="weblogin-finish" />
        <Row>
          <Button style={{ flex: 1 }} small icon="globe-outline" title="Sayfaya dön" onPress={() => setConnected(false)} />
          <Button style={{ flex: 1 }} small icon="trash-outline" title="Çerezleri sil" accessibilityLabel="Bu sitenin çerezlerini telefondan sil" onPress={clearSite} />
        </Row>
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <RouterStack.Screen options={{ title: `Giriş, ${title}` }} />
      {noteOpen ? (
        <View style={{ padding: space.sm }}>
          <Notice kind="warn" action={<Button small title="Tamam" onPress={() => setNoteOpen(false)} />}>
            {GOOGLE_NOTE}
          </Notice>
        </View>
      ) : null}
      <View style={{ flex: 1 }}>
        <WebView
          key={webKey}
          ref={web}
          source={{ uri: startUrl }}
          style={{ flex: 1 }}
          // Yeni pencere/popup (target=_blank, window.open) aynı WebView'da açılır.
          setSupportMultipleWindows={false}
          javaScriptCanOpenWindowsAutomatically
          thirdPartyCookiesEnabled
          domStorageEnabled
          cacheEnabled
          // Varsayılan beyaz liste http(s) dışını Linking'e verir; karar onShouldStartLoadWithRequest'te.
          originWhitelist={['*']}
          setBuiltInZoomControls={false}
          startInLoadingState
          renderLoading={() => <View style={{ position: 'absolute', inset: 0, padding: space.lg, backgroundColor: c.bg }}><Loading rows={3} /></View>}
          onShouldStartLoadWithRequest={(req) => {
            const d = decideNav(req.url);
            if (d.allow) return true;
            // intent:, linkedin:, market:, voyager: ... uygulamaya geçme, sayfada kal.
            setBlocked(true);
            return false;
          }}
          injectedJavaScript={INJECT_NAV}
          onMessage={(e: WebViewMessageEvent) => {
            const m = parsePageMsg(e.nativeEvent.data);
            if (!m) return;
            if (m.ua) ua.current = m.ua;
            if (m.empty && m.url && !/^about:/i.test(m.url)) setBlank(true);
          }}
          onLoadStart={() => {
            setLoadErr('');
            setBlank(false);
          }}
          onError={(e) => setLoadErr(loadErrorText(e.nativeEvent.description))}
          onHttpError={(e) => setLoadErr(loadErrorText(undefined, e.nativeEvent.statusCode))}
          onRenderProcessGone={() => setLoadErr('Sayfa kapandı.')}
          renderError={() => <View />}
          onNavigationStateChange={(n: WebViewNavigation) => {
            canBack.current = n.canGoBack;
            // Adres değişimi kanıt değil; yalnız kontrolü tetikler.
            if (!n.loading && /^https?:/i.test(n.url) && !isLoginRedirect(n.url)) void check(false);
          }}
          accessibilityLabel={`${title} giriş sayfası`}
          testID="weblogin-webview"
        />
        {hidden.element}
        {loadErr || blank ? (
          <View style={{ position: 'absolute', inset: 0, backgroundColor: c.bg, justifyContent: 'center', padding: space.xl }}>
            <Empty
              icon={loadErr ? 'cloud-offline-outline' : 'document-outline'}
              title={loadErr ? 'Sayfa açılamadı' : 'Sayfa boş kaldı'}
              action={<Button kind="primary" title="Yeniden yükle" icon="refresh" onPress={reload} />}
            >
              {loadErr || 'Site sonraki sayfayı açmadı.'}
            </Empty>
          </View>
        ) : null}
      </View>
      <View style={{ padding: space.md, paddingBottom: Math.max(insets.bottom, space.md), gap: space.sm, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface }}>
        {blocked ? <Txt variant="tiny" muted>Site uygulamaya geçmek istedi; sayfa burada kaldı.</Txt> : null}
        {phase.k === 'error' ? <Notice kind="err">{phase.text}</Notice> : null}
        {checkMsg ? <Notice kind="warn">{checkMsg}</Notice> : null}
        <Button kind="primary" icon="checkmark-done" title="Girişi tamamladım" busy={checking} onPress={() => void check(true)} testID="weblogin-done" />
        <Row>
          <Button style={{ flex: 1 }} small icon="refresh" title="Yeniden yükle" onPress={reload} />
          <Button style={{ flex: 1 }} small icon="arrow-back" title="Vazgeç" onPress={() => router.back()} />
        </Row>
      </View>
    </View>
  );
}
