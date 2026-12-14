import { useEffect, useRef, useState } from 'react';
import { Keyboard, Platform, StyleSheet, View, type LayoutChangeEvent } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useGlobalSearchParams, usePathname, useRouter, type Href } from 'expo-router';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '@/lib/auth';
import { useWide } from '@/lib/layout';
import { getItem, setItem } from '@/lib/storage';
import { BUBBLE_SIZE, bubbleBounds, bubbleHidden, clamp, defaultPos, isTap, jobFromRoute, parsePos, snap, toXY, type BubblePos } from './logic';
import AssistantSheet from './Sheet';
import { BUBBLE_KEYS, chat, loadBubblePrefs, useBubblePrefs } from './store';

/** Birincil çivit; iki temada da beyaz simgeyle okunur. */
const INDIGO = '#4F46E5';
const TAB_ROUTES = ['/', '/basvurular', '/ben'];

function useKeyboardOpen() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const a = Keyboard.addListener('keyboardDidShow', () => setOpen(true));
    const b = Keyboard.addListener('keyboardDidHide', () => setOpen(false));
    return () => {
      a.remove();
      b.remove();
    };
  }, []);
  return open;
}

/** Kök düzende tek sefer: sürüklenebilir asistan balonu ve alt sayfası. */
export default function AssistantBubble() {
  const { token } = useAuth();
  const prefs = useBubblePrefs();
  const pathname = usePathname();
  const params = useGlobalSearchParams();
  const router = useRouter();
  const wide = useWide();
  const insets = useSafeAreaInsets();
  const keyboard = useKeyboardOpen();
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [pos, setPos] = useState<BubblePos | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [sheet, setSheet] = useState(false);

  useEffect(() => {
    if (!prefs.loaded) void loadBubblePrefs();
  }, [prefs.loaded]);
  useEffect(() => {
    getItem(BUBBLE_KEYS.pos)
      .then((raw) => setPos(parsePos(raw)))
      .catch(() => {})
      .finally(() => setLoaded(true));
  }, []);

  const bounds = size ? bubbleBounds(size.w, size.h, insets, !wide && TAB_ROUTES.includes(pathname)) : null;
  const cur = bounds ? toXY(pos ?? defaultPos(bounds), bounds) : { x: 0, y: 0 };
  const x = useSharedValue(cur.x);
  const y = useSharedValue(cur.y);
  const start = useSharedValue({ x: 0, y: 0 });
  const moved = useRef({ dx: 0, dy: 0 });

  useEffect(() => {
    x.value = withSpring(cur.x, { damping: 20 });
    y.value = withSpring(cur.y, { damping: 20 });
  }, [cur.x, cur.y, x, y]);

  function open() {
    const job = jobFromRoute(pathname, params as Record<string, string | string[] | undefined>);
    if (job) chat.set({ jobId: job });
    setSheet(true);
  }

  function release(dx: number, dy: number) {
    if (!bounds) return;
    if (isTap(dx, dy)) {
      x.value = withSpring(cur.x);
      y.value = withSpring(cur.y);
      open();
      return;
    }
    const next = snap(start.value.x + dx, start.value.y + dy, bounds);
    const p = toXY(next, bounds);
    x.value = withSpring(p.x, { damping: 20 });
    y.value = withSpring(p.y, { damping: 20 });
    setPos(next);
    void setItem(BUBBLE_KEYS.pos, JSON.stringify(next)).catch(() => {});
  }

  const pan = usePanGesture({
    runOnJS: true,
    minDistance: 0,
    onBegin: () => {
      start.value = { x: x.value, y: y.value };
      moved.current = { dx: 0, dy: 0 };
    },
    onUpdate: (e) => {
      moved.current = { dx: e.translationX, dy: e.translationY };
      if (!bounds || isTap(e.translationX, e.translationY)) return;
      x.value = clamp(start.value.x + e.translationX, bounds.minX, bounds.maxX);
      y.value = clamp(start.value.y + e.translationY, bounds.minY, bounds.maxY);
    },
    onFinalize: () => release(moved.current.dx, moved.current.dy),
  });

  const style = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }, { translateY: y.value }] }));

  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    if (!size || size.w !== width || size.h !== height) setSize({ w: width, h: height });
  };

  const hidden = bubbleHidden({ authed: !!token, enabled: prefs.enabled, keyboard, pathname });
  if (!token || !prefs.enabled) return null;

  return (
    <>
      <View testID="assistant-layer" pointerEvents="box-none" style={StyleSheet.absoluteFill} onLayout={onLayout}>
        {!hidden && !sheet && bounds && loaded ? (
          <GestureDetector gesture={pan}>
            <Animated.View
              testID="assistant-bubble"
              accessible
              accessibilityRole="button"
              accessibilityLabel="Asistan"
              accessibilityActions={[{ name: 'activate' }]}
              onAccessibilityAction={open}
              style={[
                styles.bubble,
                Platform.OS === 'web' ? ({ cursor: 'grab', userSelect: 'none', touchAction: 'none' } as object) : null,
                style,
              ]}
            >
              <Ionicons name="chatbubble-ellipses" size={24} color="#FFFFFF" />
            </Animated.View>
          </GestureDetector>
        ) : null}
      </View>
      <AssistantSheet
        visible={sheet}
        onClose={() => setSheet(false)}
        onFull={() => {
          setSheet(false);
          router.push('/asistan' as Href);
        }}
      />
    </>
  );
}

const styles = StyleSheet.create({
  bubble: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: BUBBLE_SIZE,
    height: BUBBLE_SIZE,
    borderRadius: BUBBLE_SIZE / 2,
    backgroundColor: INDIGO,
    alignItems: 'center',
    justifyContent: 'center',
    shadowColor: '#1B1A3D',
    shadowOpacity: 0.22,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 4 },
    elevation: 6,
  },
});
