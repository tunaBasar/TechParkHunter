/**
 * Gizli WebView: bir adresi telefonun kendi oturumu ve IP'siyle açar, enjekte edilen betiğin
 * mesajını bekler. Kullanıcıya görünmez (1x1, saydam), sayfa başına tek adres; site başına bir örnek.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Platform, View } from 'react-native';
import { WebView as RNWebView } from 'react-native-webview';
import type { AndroidWebViewProps } from 'react-native-webview/lib/WebViewTypes';
import { decideNav } from '@/features/weblogin/nav';

const WebView = RNWebView as unknown as React.ComponentType<AndroidWebViewProps>;

export const hiddenSupported = Platform.OS !== 'web';

type Job = { url: string; inject: string; resolve: (m: Record<string, unknown> | null) => void; timer: ReturnType<typeof setTimeout>; status?: number; navs: string[]; last?: Record<string, unknown> };

export function useHiddenPage() {
  const [cur, setCur] = useState<{ url: string; inject: string; n: number } | null>(null);
  const job = useRef<Job | null>(null);
  const n = useRef(0);
  const mounted = useRef(true);

  const finish = useCallback((m: Record<string, unknown> | null) => {
    const j = job.current;
    if (!j) return;
    clearTimeout(j.timer);
    job.current = null;
    if (mounted.current) setCur(null);
    // Gezinilen adresler: yoklama, giriş ekranıyla aynı kanıtı (yönlendirme zinciri) kullanır.
    j.resolve(m ? { ...m, navs: j.navs } : j.navs.length ? { timeout: true, navs: j.navs } : null);
  }, []);

  // Ekran kapanınca WebView de gider: bekleyen iş zaman aşımını beklemeden biter, ortak kuyruk tıkanmaz.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      finish(null);
    };
  }, [finish]);

  /** Adresi açar; betik mesajı ya da zaman aşımında (null) çözülür. */
  const load = useCallback(
    (url: string, inject: string, timeoutMs = 25_000) =>
      new Promise<Record<string, unknown> | null>((resolve) => {
        if (!hiddenSupported || !mounted.current) return resolve(null);
        if (job.current) finish(null);
        // Zaman aşımı: oturum yoklamasının son ara durumu (varsa) karara girer.
        const timer = setTimeout(() => {
          const last = job.current?.last;
          finish(last ? { ...last, timeout: true, settled: false } : null);
        }, timeoutMs);
        job.current = { url, inject, resolve, timer, navs: [] };
        n.current += 1;
        setCur({ url, inject, n: n.current });
      }),
    [finish],
  );

  const element =
    cur && hiddenSupported ? (
      // Telefon boyutunda, ekran dışında: 1x1 görünüm alanı sayfaların farklı (ya da hiç) çizilmesine yol açıyordu.
      <View pointerEvents="none" style={{ position: 'absolute', left: -10000, top: 0, width: 390, height: 780, opacity: 0, overflow: 'hidden' }} importantForAccessibility="no-hide-descendants">
        <WebView
          key={cur.n}
          source={{ uri: cur.url }}
          originWhitelist={['*']}
          thirdPartyCookiesEnabled
          domStorageEnabled
          setSupportMultipleWindows={false}
          injectedJavaScript={cur.inject}
          // Oturum yoklaması belge başında da verilir: yükleme hiç bitmeyen sayfada da çalışsın (betik çift çalışmaz).
          injectedJavaScriptBeforeContentLoaded={cur.inject.includes('__tphProbe') ? cur.inject : undefined}
          onShouldStartLoadWithRequest={(r) => {
            const ok = decideNav(r.url).allow;
            // Uygulamaya geçiş (intent://, voyager://) engellenir; o anki ana belge adresi kanıttır.
            if (!ok && r.mainDocumentURL && job.current) job.current.navs.push(r.mainDocumentURL);
            else if (ok && r.isTopFrame !== false && job.current && /^https?:/i.test(r.url)) job.current.navs.push(r.url);
            return ok;
          }}
          onNavigationStateChange={(nav) => {
            if (job.current && /^https?:/i.test(nav.url) && job.current.navs[job.current.navs.length - 1] !== nav.url) job.current.navs.push(nav.url);
          }}
          onMessage={(e) => {
            try {
              const m = JSON.parse(e.nativeEvent.data) as Record<string, unknown>;
              const st = job.current?.status;
              if (!m || typeof m !== 'object' || typeof m.url !== 'string' || /^about:/i.test(m.url)) return;
              // Ara durum: saklanır, iş sürer.
              if (m.interim === true) {
                if (job.current) job.current.last = st ? { ...m, status: st } : m;
                return;
              }
              finish(st ? { ...m, status: st } : m);
            } catch {
              // yok say
            }
          }}
          onError={() => finish({ error: true })}
          onHttpError={(e) => {
            const st = e.nativeEvent.statusCode;
            // 429 ve 999 (LinkedIn bot yanıtı): sayfayı beklemeden bildir; diğerlerinde sayfa betiği yine çalışır.
            if (st === 429 || st === 999) finish({ url: e.nativeEvent.url || cur.url, status: st, error: true });
            else if (job.current) job.current.status = st;
          }}
        />
      </View>
    ) : null;

  /** Sayfa hâlâ ekranda mı. false iken gelen null sonuç yarım kalmış kontroldür, oturum hakkında bilgi vermez. */
  const alive = useCallback(() => mounted.current, []);

  return { element, load, alive, busy: !!cur };
}
