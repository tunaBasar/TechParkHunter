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
import { buildCookiePayload } from './cookies';
import { INJECT_NAV, decideNav, loadErrorText, looksLoggedIn, parsePageMsg } from './nav';
import { PHONE_ONLY_TEXT, cookieResultText } from '@/features/platforms/status';
import { clearAllCookies, clearSiteCookies, cookiesSupported, readCookies } from './nativeCookies';

// WebViewProps (iOS & Android & Windows kesişimi) TS 6 ile `never`e indirgeniyor; yalnızca
// Android kullanıldığı için Android prop tipleriyle sarılır.
type WVRef = { goBack: () => void; reload: () => void; stopLoading: () => void };
const WebView = RNWebView as unknown as React.ComponentType<AndroidWebViewProps & { ref?: React.Ref<WVRef> }>;

export const GOOGLE_NOTE =
  "Google ya da Apple ile giriş uygulama içinde çalışmaz; hesabın Google ile açıldıysa sitede 'şifremi unuttum' ile bir şifre belirle.";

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
    if (e.status === 404) return { k: 'error', text: 'Sunucu uygulama içi girişi henüz desteklemiyor. Sunucu güncellenince tekrar dene ya da uzak tarayıcıda giriş yap.' };
    if (e.status === 400) return { k: 'error', text: `Sunucu çerezleri kabul etmedi: ${e.message}` };
    return { k: 'error', text: e.message };
  }
  return { k: 'error', text: 'Çerezler okunamadı ya da gönderilemedi.' };
}

export default function WebLoginScreen({ site }: { site: string }) {
  const sites = useQuery({ queryKey: ['live-sites'], queryFn: api.live.sites, retry: false, staleTime: 60_000 });
  if (!cookiesSupported || Platform.OS === 'web') {
    return (
      <Centered>
        <Empty icon="phone-portrait-outline" title="Uygulama içi giriş yalnızca telefonda" action={<RemoteButton site={site} />}>
          Masaüstünde uzak tarayıcıda fare ve klavyeyle giriş yapabilirsin.
        </Empty>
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
          title={missing ? 'Sunucu bu özelliği henüz desteklemiyor' : 'Site listesi alınamadı'}
          action={
            <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
              {!missing ? <Button title="Tekrar dene" icon="refresh" onPress={() => sites.refetch()} /> : null}
              <RemoteButton site={site} />
            </View>
          }
        >
          {missing ? 'Sunucu güncellenince uygulama içinden giriş yapabilirsin. Şimdilik uzak tarayıcıda giriş yap.' : (sites.error as Error).message}
        </Empty>
      </Centered>
    );
  }
  const s = sites.data?.find((x) => x.site === site);
  if (!s) {
    return (
      <Centered>
        <Empty icon="help-circle-outline" title="Bu site için uygulama içi giriş yok" action={<RemoteButton site={site} />} />
      </Centered>
    );
  }
  return <WebLogin s={s} />;
}

function Centered({ children }: { children: React.ReactNode }) {
  const { c } = useTheme();
  return <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>{children}</View>;
}

function RemoteButton({ site }: { site: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  return (
    <View style={{ gap: space.sm, alignSelf: 'stretch' }}>
      <Button
        title="Uzak tarayıcıda giriş"
        icon="desktop-outline"
        busy={busy}
        onPress={async () => {
          setBusy(true);
          setErr('');
          try {
            const r = await api.live.login(site);
            router.replace({ pathname: '/canli/[id]', params: { id: r.session_id } });
          } catch (e) {
            setErr((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      />
      {err ? <Txt variant="small" color="danger">{err}</Txt> : null}
    </View>
  );
}

function WebLogin({ s }: { s: LiveSite }) {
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
        setPhase({ k: 'error', text: 'Bu sitede çerez bulunamadı. Önce sayfada giriş yap, sonra tekrar bas.' });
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

  /** Giriş tamam: sayfa yerine "Bağlandı" ekranı. Sunucuya erişemeyen sitede çerez gönderilmez. */
  const onConnected = useCallback(() => {
    if (connected) return;
    setConnected(true);
    web.current?.stopLoading();
    void qc.invalidateQueries({ queryKey: ['phone-check', s.site] });
    if (s.server_reachable) void submit();
  }, [connected, qc, s, submit]);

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
        <RouterStack.Screen options={{ title: `${title} bağlandı` }} />
        <Empty icon="checkmark-circle-outline" title={`${title} bağlandı`}>
          {s.server_reachable ? 'Telefonda giriş tamam. Çerezler sunucu tarayıcısına aktarılıyor.' : PHONE_ONLY_TEXT}
        </Empty>
        {s.server_reachable ? (
          phase.k === 'sending' ? (
            <Loading rows={1} />
          ) : phase.k === 'done' ? (
            <Notice kind={phase.kind} action={phase.kind !== 'ok' ? <Button small title="Yeniden dene" icon="refresh" onPress={submit} /> : undefined}>
              {phase.text}
            </Notice>
          ) : phase.k === 'busy' ? (
            <Notice kind="warn" action={<Button small title="Yeniden dene" icon="refresh" onPress={submit} />}>
              Sunucu tarayıcısı şu an meşgul. Biraz sonra yeniden dene.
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
      <RouterStack.Screen options={{ title: `Giriş · ${title}` }} />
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
          source={{ uri: s.login_url }}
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
            if (looksLoggedIn(s.login_url, req.mainDocumentURL || '')) onConnected();
            return false;
          }}
          injectedJavaScript={INJECT_NAV}
          onMessage={(e: WebViewMessageEvent) => {
            const m = parsePageMsg(e.nativeEvent.data);
            if (!m) return;
            if (m.ua) ua.current = m.ua;
            if (m.url && looksLoggedIn(s.login_url, m.url)) onConnected();
            else if (m.empty && m.url && !/^about:/i.test(m.url)) setBlank(true);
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
            if (!n.loading && looksLoggedIn(s.login_url, n.url)) onConnected();
          }}
          accessibilityLabel={`${title} giriş sayfası`}
          testID="weblogin-webview"
        />
        {loadErr || blank ? (
          <View style={{ position: 'absolute', inset: 0, backgroundColor: c.bg, justifyContent: 'center', padding: space.xl }}>
            <Empty
              icon={loadErr ? 'cloud-offline-outline' : 'document-outline'}
              title={loadErr ? 'Sayfa açılamadı' : 'Sayfa boş kaldı'}
              action={<Button kind="primary" title="Yeniden yükle" icon="refresh" onPress={reload} />}
            >
              {loadErr || 'Site bir sonraki sayfayı açmadı. Yeniden yükle; girişin tamamsa aşağıdan "Girişi tamamladım"a bas.'}
            </Empty>
          </View>
        ) : null}
      </View>
      <View style={{ padding: space.md, paddingBottom: Math.max(insets.bottom, space.md), gap: space.sm, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface }}>
        {blocked ? <Txt variant="tiny" muted>Site uygulamaya geçmek istedi; sayfa burada kaldı.</Txt> : null}
        {phase.k === 'error' ? <Notice kind="err">{phase.text}</Notice> : null}
        <Button kind="primary" icon="checkmark-done" title="Girişi tamamladım" onPress={onConnected} testID="weblogin-done" />
        <Row>
          <Button style={{ flex: 1 }} small icon="refresh" title="Yeniden yükle" onPress={reload} />
          <Button style={{ flex: 1 }} small icon="arrow-back" title="Vazgeç" onPress={() => router.back()} />
        </Row>
      </View>
    </View>
  );
}
