/**
 * Gizli WebView: bir adresi telefonun kendi oturumu ve IP'siyle açar, enjekte edilen betiğin
 * mesajını bekler. Kullanıcıya görünmez (1x1, saydam), aynı anda tek sayfa.
 */
import { useCallback, useRef, useState } from 'react';
import { Platform, View } from 'react-native';
import { WebView as RNWebView } from 'react-native-webview';
import type { AndroidWebViewProps } from 'react-native-webview/lib/WebViewTypes';
import { decideNav } from '@/features/weblogin/nav';

const WebView = RNWebView as unknown as React.ComponentType<AndroidWebViewProps>;

export const hiddenSupported = Platform.OS !== 'web';

type Job = { url: string; inject: string; resolve: (m: Record<string, unknown> | null) => void; timer: ReturnType<typeof setTimeout> };

export function useHiddenPage() {
  const [cur, setCur] = useState<{ url: string; inject: string; n: number } | null>(null);
  const job = useRef<Job | null>(null);
  const n = useRef(0);

  const finish = useCallback((m: Record<string, unknown> | null) => {
    const j = job.current;
    if (!j) return;
    clearTimeout(j.timer);
    job.current = null;
    setCur(null);
    j.resolve(m);
  }, []);

  /** Adresi açar; betik mesajı ya da zaman aşımında (null) çözülür. */
  const load = useCallback(
    (url: string, inject: string, timeoutMs = 25_000) =>
      new Promise<Record<string, unknown> | null>((resolve) => {
        if (!hiddenSupported) return resolve(null);
        if (job.current) finish(null);
        const timer = setTimeout(() => finish(null), timeoutMs);
        job.current = { url, inject, resolve, timer };
        n.current += 1;
        setCur({ url, inject, n: n.current });
      }),
    [finish],
  );

  const element =
    cur && hiddenSupported ? (
      <View pointerEvents="none" style={{ position: 'absolute', width: 1, height: 1, opacity: 0, overflow: 'hidden' }} importantForAccessibility="no-hide-descendants">
        <WebView
          key={cur.n}
          source={{ uri: cur.url }}
          originWhitelist={['*']}
          thirdPartyCookiesEnabled
          domStorageEnabled
          setSupportMultipleWindows={false}
          injectedJavaScript={cur.inject}
          onShouldStartLoadWithRequest={(r) => decideNav(r.url).allow}
          onMessage={(e) => {
            try {
              const m = JSON.parse(e.nativeEvent.data) as Record<string, unknown>;
              if (m && typeof m === 'object' && typeof m.url === 'string' && !/^about:/i.test(m.url)) finish(m);
            } catch {
              // yok say
            }
          }}
          onError={() => finish({ error: true })}
        />
      </View>
    ) : null;

  return { element, load, busy: !!cur };
}
