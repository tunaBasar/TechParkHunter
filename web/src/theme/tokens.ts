/**
 * Tasarım token'ları: tek kaynak. Gerekçe ve kullanım: docs/design/2026-12-arayuz.md
 * Eklenti aynı değerleri buradan alır; değer değişirse ikisi birlikte değişir.
 */

/** Açık mor: lavanta zemin, beyaz yüzey, koyu lacivert metin, çivit vurgu. Puan ve aşama renkleri anlamını korur. */
export const light = {
  bg: '#F6F5FD',
  surface: '#FFFFFF',
  surface2: '#EEEDFB',
  text: '#1B1A3D',
  muted: '#55546E',
  faint: '#6E6D88',
  border: '#E2E0F3',
  primary: '#4F46E5',
  onPrimary: '#FFFFFF',
  primarySoft: '#ECEBFE',
  onPrimarySoft: '#3730A3',
  // Çip vurgusu: pembe
  pink: '#A3245A',
  pinkBg: '#FCE8F1',
  // Puan bantları ve genel durum dili
  apply: '#256B43',
  applyBg: '#E3F4E8',
  maybe: '#8A580C',
  maybeBg: '#FBEFD9',
  skip: '#5E5D72',
  skipBg: '#EEEDF4',
  danger: '#A3372E',
  dangerBg: '#FBE5E2',
  info: '#4338CA',
  infoBg: '#ECEBFE',
  // Başvuru aşamaları
  stageApplied: '#4338CA',
  stageReplied: '#7C3AED',
  stageInterview: '#8A580C',
  stageOffer: '#256B43',
  stageRejected: '#A3372E',
  stageWithdrawn: '#6E6D88',
  overlay: 'rgba(27,26,61,0.42)',
};

export type Colors = typeof light;

export const dark: Colors = {
  bg: '#0F1013',
  surface: '#17181C',
  surface2: '#1E2025',
  text: '#ECEDEF',
  muted: '#9A9EA6',
  faint: '#8B8D99',
  border: '#25272D',
  primary: '#A5B4FC',
  onPrimary: '#0F1013',
  primarySoft: '#23224A',
  onPrimarySoft: '#C7D2FE',
  pink: '#F5A3C7',
  pinkBg: '#33172A',
  apply: '#6FCF97',
  applyBg: '#14271C',
  maybe: '#E9B864',
  maybeBg: '#2A2214',
  skip: '#9A9EA6',
  skipBg: '#1E2025',
  danger: '#F08A80',
  dangerBg: '#2E1817',
  info: '#A5B4FC',
  infoBg: '#23224A',
  stageApplied: '#A5B4FC',
  stageReplied: '#C4B5FD',
  stageInterview: '#E9B864',
  stageOffer: '#6FCF97',
  stageRejected: '#F08A80',
  stageWithdrawn: '#8B8D99',
  overlay: 'rgba(0,0,0,0.66)',
};

/** 4'ün katları. */
export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;

/** Köşe: kontrol 8, yüzey ve kart 14, alt sayfa 16. */
export const radius = { sm: 8, md: 14, lg: 16, pill: 999 } as const;

/** Tip ölçeği (IBM Plex Sans). */
export const font = {
  tiny: 12,
  small: 14,
  body: 16,
  title: 17,
  h2: 22,
  h1: 30,
} as const;

/** expo-font ile gömülen aileler; her ağırlık ayrı aile (Android ağırlığı aile adından alır). */
export const family = {
  '400': 'IBMPlexSans_400Regular',
  '500': 'IBMPlexSans_500Medium',
  '600': 'IBMPlexSans_600SemiBold',
  '700': 'IBMPlexSans_700Bold',
} as const;
export type Weight = keyof typeof family;

/** Puan bantları: 70 ve üstü uygun, 40-69 belki, altı zayıf. */
export const scoreBand = (score: number): 'apply' | 'maybe' | 'skip' => (score >= 70 ? 'apply' : score >= 40 ? 'maybe' : 'skip');
