import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useColorScheme } from 'react-native';
import { getItem, setItem } from '@/lib/storage';
import { dark, light, type Colors } from './tokens';

export { family, font, radius, scoreBand, space, type Colors, type Weight } from './tokens';

export type ThemePref = 'dark' | 'light' | 'system';
export const THEME_KEY = 'tph_theme';
export type Theme = { dark: boolean; c: Colors; pref: ThemePref; setPref: (p: ThemePref) => void };

const ThemeCtx = createContext<Theme>({ dark: false, c: light, pref: 'light', setPref: () => {} });

/** Varsayılan koyu. Tercih cihazda saklanır, "Sistem" ise sistem şemasını izler. */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const scheme = useColorScheme();
  const [pref, setPrefState] = useState<ThemePref>('light');
  useEffect(() => {
    let off = false;
    getItem(THEME_KEY).then((v) => { if (!off && (v === 'dark' || v === 'light' || v === 'system')) setPrefState(v); }).catch(() => {});
    return () => { off = true; };
  }, []);
  const setPref = useCallback((p: ThemePref) => { setPrefState(p); setItem(THEME_KEY, p).catch(() => {}); }, []);
  const isDark = pref === 'dark' || (pref === 'system' && scheme !== 'light');
  const value = useMemo<Theme>(() => ({ dark: isDark, c: isDark ? dark : light, pref, setPref }), [isDark, pref, setPref]);
  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
