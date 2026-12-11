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

const INK = '#22406B';
const PLEX = './node_modules/@expo-google-fonts/ibm-plex-sans';

export default ({ config }: ConfigContext): ExpoConfig => {
  const gsf = googleServicesFile();
  const notifyListener = process.env.TPH_NOTIFY_LISTENER === '1';
  return {
    ...config,
    name: 'TechPark Hunter',
    slug: 'techparkhunter',
    scheme: 'techparkhunter',
    version: '1.4.9',
    orientation: 'portrait',
    icon: './assets/icon.png',
    userInterfaceStyle: 'automatic',
    backgroundColor: '#F4F5F3',
    ios: {
      bundleIdentifier: 'dev.tunabasar.techparkhunter',
      supportsTablet: true,
      config: { usesNonExemptEncryption: false },
    },
    android: {
      package: 'dev.tunabasar.techparkhunter',
      versionCode: 15,
      adaptiveIcon: {
        backgroundColor: INK,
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
      [
        'expo-font',
        {
          fonts: ['400Regular', '500Medium', '600SemiBold', '700Bold'].map((w) => `${PLEX}/${w}/IBMPlexSans_${w}.ttf`),
        },
      ],
      [
        'expo-splash-screen',
        {
          image: './assets/splash-icon.png',
          imageWidth: 160,
          resizeMode: 'contain',
          backgroundColor: INK,
          dark: { image: './assets/splash-icon.png', backgroundColor: '#111315' },
        },
      ],
      'expo-document-picker',
      ['expo-notifications', { color: INK, defaultChannel: 'default' }],
      'expo-screen-orientation',
      ['expo-share-intent', { disableIOS: true, androidIntentFilters: ['text/*'] }],
      './plugins/withReleaseSigning',
      ...(notifyListener ? ['./modules/tph-notify/app.plugin.js'] : []),
    ],
    extra: { ...config.extra, notifyListener },
    experiments: { typedRoutes: true },
  };
};
