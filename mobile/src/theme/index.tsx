import { createContext, useContext, useMemo, type ReactNode } from 'react';
import { useColorScheme } from 'react-native';
import { dark, light, type Colors } from './tokens';

export { family, font, radius, scoreBand, space, type Colors, type Weight } from './tokens';

export type Theme = { dark: boolean; c: Colors };

const ThemeCtx = createContext<Theme>({ dark: false, c: light });

/** Sistem açık/koyu temasını izler. */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const scheme = useColorScheme();
  const value = useMemo<Theme>(() => ({ dark: scheme === 'dark', c: scheme === 'dark' ? dark : light }), [scheme]);
  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
export const palettes = { light, dark };
