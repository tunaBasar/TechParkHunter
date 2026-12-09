/**
 * TphBrowser yerel modülü (yalnız Android). Web ve jest'te yerel görünüm yoktur: `TphBrowserNative` null.
 */
import { forwardRef, type ComponentType, type Ref } from 'react';
import { Platform, type ViewProps } from 'react-native';
import { requireNativeModule, requireNativeViewManager } from 'expo-modules-core';

export type EngineMode = 'full' | 'top_only';

export type BridgeMessageEvent = { frameId: string; isMainFrame: boolean; sourceOrigin: string; data: string };
export type NavStateEvent = {
  url: string;
  title: string;
  canGoBack: boolean;
  canGoForward: boolean;
  loading: boolean;
  progress: number;
  desktop: boolean;
  engineMode: EngineMode;
};
export type LoadErrorEvent = { url: string; code: number; description: string; status: number };
export type BlockedEvent = { url: string; reason: 'scheme' | 'app'; isMainFrame: boolean };

type Ev<T> = { nativeEvent: T };

export type TphBrowserProps = ViewProps & {
  url?: string;
  /** Her çerçeveye belge başında konan betik (motor). top_only'de yalnız üst çerçeveye, yükleme bitince. */
  engineScript?: string;
  desktopMode?: boolean;
  debuggingEnabled?: boolean;
  onBridgeMessage?: (e: Ev<BridgeMessageEvent>) => void;
  onNavState?: (e: Ev<NavStateEvent>) => void;
  onLoadError?: (e: Ev<LoadErrorEvent>) => void;
  onBlocked?: (e: Ev<BlockedEvent>) => void;
  onEngineMode?: (e: Ev<{ mode: EngineMode }>) => void;
};

/** Görünüm üzerindeki komutlar (hepsi ana iş parçacığında çalışır). */
export type TphBrowserHandle = {
  postToFrame(frameId: string, json: string): Promise<boolean>;
  broadcast(json: string): Promise<number>;
  goBack(): Promise<boolean>;
  goForward(): Promise<boolean>;
  reload(): Promise<void>;
  stopLoading(): Promise<void>;
  loadUrl(url: string): Promise<void>;
  evalInTop(js: string): Promise<void>;
  hideKeyboard(): Promise<void>;
  scrollFocusedIntoView(): Promise<void>;
};

let NativeView: ComponentType<TphBrowserProps & { ref?: Ref<TphBrowserHandle> }> | null = null;
let NativeModule: { isFullEngineSupported(): boolean } | null = null;
if (Platform.OS === 'android') {
  try {
    NativeView = requireNativeViewManager('TphBrowser');
    NativeModule = requireNativeModule('TphBrowser');
  } catch {
    NativeView = null;
  }
}

export const tphBrowserAvailable = NativeView !== null;

export function isFullEngineSupported(): boolean {
  try {
    return NativeModule?.isFullEngineSupported() ?? false;
  } catch {
    return false;
  }
}

export const TphBrowserView = forwardRef<TphBrowserHandle, TphBrowserProps>(function TphBrowserView(props, ref) {
  if (!NativeView) return null;
  const V = NativeView;
  return <V {...props} ref={ref} />;
});
