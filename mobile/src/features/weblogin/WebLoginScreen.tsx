/**
 * Uygulama içi giriş (Android): site giriş sayfası yerel WebView'da açılır, kullanıcı normal
 * giriş yapar (Android otomatik doldurma çalışır), "Girişi tamamladım" ile sitenin cookie_urls
 * adreslerindeki çerezler (HttpOnly dahil) okunup POST /api/live/cookies ile sunucu tarayıcısına
 * aktarılır. Çerez değerleri loglanmaz, state'e/önbelleğe/diske yazılmaz.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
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
import { buildCookiePayload, resultText } from './cookies';
import { clearAllCookies, clearSiteCookies, cookiesSupported, readCookies } from './nativeCookies';

// WebViewProps (iOS & Android & Windows kesişimi) TS 6 ile `never`e indirgeniyor; yalnızca
// Android kullanıldığı için Android prop tipleriyle sarılır.
type WVRef = { goBack: () => void; reload: () => void };
const WebView = RNWebView as unknown as React.ComponentType<AndroidWebViewProps & { ref?: React.Ref<WVRef> }>;

export const GOOGLE_NOTE =
  "Google ya da Apple ile giriş uygulama içinde çalışmaz; hesabın Google ile açıldıysa sitede 'şifremi unuttum' ile bir şifre belirle.";

type Phase =
  | { k: 'idle' }
  | { k: 'sending' }
  | { k: 'done'; kind: 'ok' | 'warn' | 'info'; text: string }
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
  const insets = useSafeAreaInsets();
  const web = useRef<WVRef>(null);
  const canBack = useRef(false);
  const ua = useRef<string | null>(null);
  const [phase, setPhase] = useState<Phase>({ k: 'idle' });
  const [cleared, setCleared] = useState<'' | 'site' | 'partial' | 'all'>('');
  const [noteOpen, setNoteOpen] = useState(true);
  const urls = s.cookie_urls.length ? s.cookie_urls : [new URL(s.login_url).origin];
  const title = s.label || s.site;

  // Donanım geri tuşu önce WebView geçmişinde geri gider.
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (canBack.current) {
        web.current?.goBack();
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, []);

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
      setPhase({ k: 'done', ...resultText(r.logged_in, r.added) });
    } catch (e) {
      setPhase(errorText(e));
    }
    // urls her render'da aynı içerik; s değişmedikçe yeterli
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s]);

  const clearSite = async () => {
    const left = await clearSiteCookies(urls).catch(() => -1);
    setCleared(left === 0 ? 'site' : 'partial');
  };
  const clearAll = async () => {
    await clearAllCookies().catch(() => {});
    setCleared('all');
    web.current?.reload();
  };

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
      <WebView
        ref={web}
        source={{ uri: s.login_url }}
        style={{ flex: 1 }}
        // Yeni pencere/popup (target=_blank, window.open) aynı WebView'da açılır.
        setSupportMultipleWindows={false}
        javaScriptCanOpenWindowsAutomatically
        thirdPartyCookiesEnabled
        domStorageEnabled
        cacheEnabled
        startInLoadingState
        renderLoading={() => <View style={{ position: 'absolute', inset: 0, padding: space.lg }}><Loading rows={3} /></View>}
        injectedJavaScript="window.ReactNativeWebView.postMessage(JSON.stringify({ua: navigator.userAgent})); true;"
        onMessage={(e: WebViewMessageEvent) => {
          try {
            const m = JSON.parse(e.nativeEvent.data) as { ua?: unknown };
            if (typeof m.ua === 'string') ua.current = m.ua;
          } catch {
            // yok say
          }
        }}
        onNavigationStateChange={(n: WebViewNavigation) => {
          canBack.current = n.canGoBack;
        }}
        accessibilityLabel={`${title} giriş sayfası`}
        testID="weblogin-webview"
      />
      <View style={{ padding: space.md, paddingBottom: Math.max(insets.bottom, space.md), gap: space.sm, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface }}>
        {phase.k === 'done' ? <Notice kind={phase.kind}>{phase.text}</Notice> : null}
        {phase.k === 'busy' ? (
          <Notice kind="warn" action={<Button small title="Tekrar dene" icon="refresh" onPress={submit} />}>
            Sunucu tarayıcısı şu an meşgul (başka bir iş sürüyor). Biraz sonra tekrar dene.
          </Notice>
        ) : null}
        {phase.k === 'error' ? <Notice kind="err">{phase.text}</Notice> : null}
        {cleared ? (
          <Notice kind={cleared === 'partial' ? 'warn' : 'ok'} action={cleared === 'partial' ? <Button small title="Tüm uygulama içi çerezleri sil" onPress={clearAll} /> : undefined}>
            {cleared === 'site' ? 'Bu sitenin çerezleri telefondan silindi.' : cleared === 'all' ? 'Uygulama içi tarayıcının tüm çerezleri silindi.' : 'Bazı çerezler silinemedi.'}
          </Notice>
        ) : null}
        <Button kind="primary" icon="checkmark-done" title="Girişi tamamladım" busy={phase.k === 'sending'} onPress={submit} testID="weblogin-done" />
        <Row>
          {phase.k === 'done' ? (
            <Button style={{ flex: 1 }} small icon="trash-outline" title="Çerezleri sil" accessibilityLabel="Bu sitenin çerezlerini telefondan sil" onPress={clearSite} />
          ) : (
            <Button style={{ flex: 1 }} small icon="refresh" title="Sayfayı yenile" onPress={() => web.current?.reload()} />
          )}
          <Button style={{ flex: 1 }} small icon="arrow-back" title={phase.k === 'done' ? 'Bitti' : 'Vazgeç'} onPress={() => router.back()} />
        </Row>
      </View>
    </View>
  );
}
