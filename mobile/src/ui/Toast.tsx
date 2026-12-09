import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Animated, Platform, Pressable, StyleSheet, Text } from 'react-native';
import * as Haptics from 'expo-haptics';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { family, font, radius, space, useTheme } from '@/theme';

type Kind = 'ok' | 'err';
type ToastFn = (msg: string, kind?: Kind) => void;
const Ctx = createContext<ToastFn>(() => {});
export const useToast = () => useContext(Ctx);

/** Ekranın altında kısa süreli bildirim; ekran okuyucuya duyurulur. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  const [msg, setMsg] = useState<{ text: string; kind: Kind; n: number } | null>(null);
  const anim = useRef(new Animated.Value(0)).current;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const show = useCallback<ToastFn>((text, kind = 'ok') => {
    if (Platform.OS !== 'web') {
      Haptics.notificationAsync(kind === 'err' ? Haptics.NotificationFeedbackType.Error : Haptics.NotificationFeedbackType.Success).catch(() => {});
    }
    setMsg((m) => ({ text, kind, n: (m?.n ?? 0) + 1 }));
  }, []);

  useEffect(() => {
    if (!msg) return;
    Animated.timing(anim, { toValue: 1, duration: 180, useNativeDriver: Platform.OS !== 'web' }).start();
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      Animated.timing(anim, { toValue: 0, duration: 140, useNativeDriver: Platform.OS !== 'web' }).start(() => setMsg(null));
    }, msg.kind === 'err' ? 5000 : 3000);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [msg, anim]);

  return (
    <Ctx.Provider value={show}>
      {children}
      {msg ? (
        <Animated.View
          pointerEvents="box-none"
          style={[
            styles.wrap,
            { bottom: insets.bottom + 72, opacity: anim, transform: [{ translateY: anim.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }] },
          ]}
        >
          <Pressable
            accessibilityLiveRegion="polite"
            accessibilityRole={msg.kind === 'err' ? 'alert' : 'text'}
            onPress={() => setMsg(null)}
            style={[styles.toast, { backgroundColor: msg.kind === 'err' ? c.danger : c.text }]}
          >
            <Text style={{ color: msg.kind === 'err' ? c.dangerBg : c.bg, fontSize: font.small, fontFamily: family['500'] }}>{msg.text}</Text>
          </Pressable>
        </Animated.View>
      ) : null}
    </Ctx.Provider>
  );
}

const styles = StyleSheet.create({
  wrap: { position: 'absolute', left: space.lg, right: space.lg, alignItems: 'center' },
  toast: { paddingVertical: space.md, paddingHorizontal: space.lg, borderRadius: radius.md, maxWidth: 520 },
});
