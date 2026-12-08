/// <reference types="node" />
import fs from 'node:fs';
import path from 'node:path';
import type { ConfigContext, ExpoConfig } from 'expo/config';

/**
 * GOOGLE_SERVICES_JSON bir dosya yolu ise Android'e eklenir (FCM). Yoksa uygulama
 * Firebase olmadan da çalışır; bildirimler /api/notifications üzerinden okunur.
 */
function googleServicesFile(): string | undefined {
  const p = process.env.GOOGLE_SERVICES_JSON;
  if (!p) return undefined;
  const abs = path.resolve(__dirname, p);
  return fs.existsSync(abs) && fs.statSync(abs).isFile() ? abs : undefined;
}

const TEAL = '#0f766e';

export default ({ config }: ConfigContext): ExpoConfig => {
  const gsf = googleServicesFile();
  return {
    ...config,
    name: 'TechPark Hunter',
    slug: 'techparkhunter',
    scheme: 'techparkhunter',
    version: '1.3.0',
    orientation: 'portrait',
    icon: './assets/icon.png',
    userInterfaceStyle: 'automatic',
    backgroundColor: '#f3f8f7',
    ios: {
      bundleIdentifier: 'dev.tunabasar.techparkhunter',
      supportsTablet: true,
      config: { usesNonExemptEncryption: false },
    },
    android: {
      package: 'dev.tunabasar.techparkhunter',
      versionCode: 5,
      adaptiveIcon: {
        backgroundColor: TEAL,
        foregroundImage: './assets/android-icon-foreground.png',
        backgroundImage: './assets/android-icon-background.png',
        monochromeImage: './assets/android-icon-monochrome.png',
      },
      predictiveBackGestureEnabled: true,
      ...(gsf ? { googleServicesFile: gsf } : {}),
    },
    web: { favicon: './assets/favicon.png', output: 'single' },
    plugins: [
      'expo-router',
      'expo-secure-store',
      'expo-sharing',
      'expo-web-browser',
      'expo-font',
      [
        'expo-splash-screen',
        {
          image: './assets/splash-icon.png',
          imageWidth: 160,
          resizeMode: 'contain',
          backgroundColor: TEAL,
          dark: { image: './assets/splash-icon.png', backgroundColor: '#0a1413' },
        },
      ],
      'expo-document-picker',
      ['expo-notifications', { color: '#0f766e', defaultChannel: 'default' }],
      'expo-screen-orientation',
      ['expo-share-intent', { disableIOS: true, androidIntentFilters: ['text/*'] }],
      './plugins/withReleaseSigning',
    ],
    experiments: { typedRoutes: true },
  };
};
