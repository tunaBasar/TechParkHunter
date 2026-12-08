import { createContext, useContext, useMemo, type ReactNode } from 'react';
import { useColorScheme } from 'react-native';

/** Web arayüzüyle aynı palet (frontend/src/index.css). Sistem açık/koyu temasını izler. */
const light = {
  bg: '#f3f8f7',
  surface: '#ffffff',
  surface2: '#eaf2f1',
  text: '#0f2a28',
  muted: '#465c5a',
  border: '#c9dcd9',
  primary: '#0f766e',
  onPrimary: '#ffffff',
  primarySoft: '#d3f5ef',
  onPrimarySoft: '#0b4f4a',
  apply: '#166534',
  applyBg: '#dcfce7',
  maybe: '#92400e',
  maybeBg: '#fef3c7',
  skip: '#475569',
  skipBg: '#e8edf2',
  danger: '#b91c1c',
  dangerBg: '#fee2e2',
  info: '#1e40af',
  infoBg: '#dbeafe',
  overlay: 'rgba(15,42,40,0.45)',
};

export type Colors = typeof light;

const dark: Colors = {
  bg: '#0a1413',
  surface: '#12201f',
  surface2: '#182b29',
  text: '#e6f4f1',
  muted: '#9db8b4',
  border: '#2a4442',
  primary: '#2dd4bf',
  onPrimary: '#042f2e',
  primarySoft: '#0f3a37',
  onPrimarySoft: '#99f6e4',
  apply: '#86efac',
  applyBg: '#0f3320',
  maybe: '#fcd34d',
  maybeBg: '#3b2a08',
  skip: '#b6c2d0',
  skipBg: '#243040',
  danger: '#fca5a5',
  dangerBg: '#3f1414',
  info: '#93c5fd',
  infoBg: '#172554',
  overlay: 'rgba(0,0,0,0.6)',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 8, md: 14, lg: 20, pill: 999 } as const;
export const font = {
  tiny: 12,
  small: 14,
  body: 16,
  title: 18,
  h2: 20,
  h1: 26,
} as const;

export type Theme = { dark: boolean; c: Colors };

const ThemeCtx = createContext<Theme>({ dark: false, c: light });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const scheme = useColorScheme();
  const value = useMemo<Theme>(() => ({ dark: scheme === 'dark', c: scheme === 'dark' ? dark : light }), [scheme]);
  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
export const palettes = { light, dark };
