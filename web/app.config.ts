import type { ConfigContext, ExpoConfig } from 'expo/config';

const INK = '#4F46E5';
const PLEX = './node_modules/@expo-google-fonts/ibm-plex-sans';

/** Yalnız web (masaüstü): sunucu adresinde açılır, Chrome/Edge'de "Uygulamayı yükle" ile kendi penceresinde çalışır. */
export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: 'TechPark Hunter',
  slug: 'techparkhunter',
  scheme: 'techparkhunter',
  version: '2.1.0',
  icon: './assets/icon.png',
  userInterfaceStyle: 'automatic',
  backgroundColor: '#F6F5FD',
  platforms: ['web'],
  web: { favicon: './assets/favicon.png', output: 'single' },
  plugins: [
    'expo-router',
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
  ],
  extra: { ...config.extra },
  experiments: { typedRoutes: true },
});
