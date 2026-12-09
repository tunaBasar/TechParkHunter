/**
 * Tasarım token'ları: tek kaynak. Gerekçe ve kullanım: docs/design/2026-12-arayuz.md
 * Eklenti aynı değerleri buradan alır; değer değişirse ikisi birlikte değişir.
 */

/** Mürekkep ve kâğıt: nötr zemin, tek vurgu rengi, durumlar için az sayıda anlamlı renk. */
export const light = {
  bg: '#F4F5F3',
  surface: '#FFFFFF',
  surface2: '#EBEDE9',
  text: '#15191E',
  muted: '#5A636C',
  faint: '#8A929A',
  border: '#D9DCD6',
  primary: '#22406B',
  onPrimary: '#FFFFFF',
  primarySoft: '#E3E9F2',
  onPrimarySoft: '#22406B',
  // Puan bantları ve genel durum dili
  apply: '#276B45',
  applyBg: '#E2F0E6',
  maybe: '#94600F',
  maybeBg: '#F6EBD6',
  skip: '#5F6870',
  skipBg: '#ECEEEA',
  danger: '#A3372E',
  dangerBg: '#F6E2DF',
  info: '#22406B',
  infoBg: '#E3E9F2',
  // Başvuru aşamaları
  stageApplied: '#22406B',
  stageReplied: '#5B4BA6',
  stageInterview: '#94600F',
  stageOffer: '#276B45',
  stageRejected: '#A3372E',
  stageWithdrawn: '#8A929A',
  overlay: 'rgba(21,25,30,0.42)',
};

export type Colors = typeof light;

export const dark: Colors = {
  bg: '#0F1013',
  surface: '#17181C',
  surface2: '#1E2025',
  text: '#ECEDEF',
  muted: '#9A9EA6',
  faint: '#686C75',
  border: '#25272D',
  primary: '#8EA4FF',
  onPrimary: '#0F1013',
  primarySoft: '#1C2238',
  onPrimarySoft: '#C3CEFF',
  apply: '#6FCF97',
  applyBg: '#14271C',
  maybe: '#E9B864',
  maybeBg: '#2A2214',
  skip: '#9A9EA6',
  skipBg: '#1E2025',
  danger: '#F08A80',
  dangerBg: '#2E1817',
  info: '#8EA4FF',
  infoBg: '#1C2238',
  stageApplied: '#8EA4FF',
  stageReplied: '#B7A6FF',
  stageInterview: '#E9B864',
  stageOffer: '#6FCF97',
  stageRejected: '#F08A80',
  stageWithdrawn: '#686C75',
  overlay: 'rgba(0,0,0,0.66)',
};

/** 4'ün katları. */
export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;

/** Köşe: kontrol 6, yüzey 10, alt sayfa 16. Her şeye aynı yuvarlak verilmez. */
export const radius = { sm: 6, md: 10, lg: 16, pill: 999 } as const;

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
