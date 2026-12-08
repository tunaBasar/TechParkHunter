/**
 * Yerel canlı görünüm: sunucudaki tarayıcının ekran akışı + dokunma/kaydırma/klavye.
 * Protokol: ./protocol.ts. Otomasyon son adımda durur; "Başvur"a yalnızca kullanıcı basar.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, TextInput, View, useWindowDimensions, type LayoutChangeEvent } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import { useQuery } from '@tanstack/react-query';
import { z } from 'zod';
import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import * as ScreenOrientation from 'expo-screen-orientation';
import { GestureDetector, usePanGesture, usePinchGesture, useSimultaneousGestures, useTapGesture, useExclusiveGestures } from 'react-native-gesture-handler';
import Animated, { useAnimatedStyle, useSharedValue } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { ApiError, request } from '@/api/client';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { Button, ConfirmSheet, Empty, Notice, tap as tapHaptic } from '@/ui';
import { font, radius, space, useTheme } from '@/theme';
import { clampZoom, dragToScroll, fitRect, mapTap, NO_ZOOM, type Size, type Zoom } from './geometry';
import { diffInput, keyEventToMsg, SENTINEL, STATE_TEXT, wheelToDy, type LiveKey } from './protocol';
import { FrameView } from './FrameView';
import { useLiveSocket, type Conn } from './useLiveSocket';

const Info = z
  .object({
    id: z.string(),
    kind: z.string().nullish().transform((v) => (v === 'login' ? 'login' : 'apply')),
    site: z.string().nullish().transform((v) => v ?? ''),
    state: z.string().nullish().transform((v) => v ?? ''),
    reason: z.string().nullish().transform((v) => v ?? ''),
    packet_id: z.string().nullish().transform((v) => v ?? null),
    idle_timeout_s: z.number().nullish(),
  })
  .loose();
type Info = z.infer<typeof Info>;

const BANNER = {
  apply: ["Başvur'a sen bas.", 'Otomasyon son adımda durdu, göndermeyi yalnızca sen yaparsın.'],
  login: ['Giriş yap.', 'Google/Apple ile giriş bu tarayıcıda çalışmaz, e-posta ve şifre kullan. Bitince oturumu kapat.'],
} as const;

const CONN_TEXT: Record<Conn, string> = {
  connecting: 'Bağlanıyor…',
  open: 'Canlı',
  retrying: 'Yeniden bağlanıyor…',
  paused: 'Duraklatıldı (uygulama arka planda)',
  ended: 'Bağlantı kapalı',
};

export default function LiveScreen({ sessionId }: { sessionId: string }) {
  const info = useQuery({
    queryKey: ['live', sessionId],
    queryFn: () => request('GET', `/live/${encodeURIComponent(sessionId)}`, Info),
    retry: false,
  });
  if (info.isLoading) return <Centered><Notice>Oturum bilgisi alınıyor…</Notice></Centered>;
  if (info.isError || !info.data) {
    const gone = info.error instanceof ApiError && info.error.status === 404;
    return (
      <Centered>
        <Empty icon="tv-outline" title={gone ? 'Oturum bulunamadı ya da kapandı' : 'Canlı görünüm açılamadı'} action={<Button title="Geri dön" icon="arrow-back" onPress={() => router.back()} />}>
          {gone ? 'Oturum boşta kaldığı için kapanmış olabilir. İlan sayfasından yeniden başlatabilirsin.' : (info.error as Error)?.message}
        </Empty>
      </Centered>
    );
  }
  if (info.data.state === 'closed' || info.data.state === 'error') {
    return (
      <Centered>
        <Empty icon="tv-outline" title="Oturum kapandı" action={<Button title="Geri dön" icon="arrow-back" onPress={() => router.back()} />}>
          {info.data.reason || 'Bu canlı oturum artık açık değil.'}
        </Empty>
      </Centered>
    );
  }
  return <Live sessionId={sessionId} info={info.data} />;
}

function Centered({ children }: { children: React.ReactNode }) {
  const { c } = useTheme();
  return <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>{children}</View>;
}

function Live({ sessionId, info }: { sessionId: string; info: Info }) {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  const win = useWindowDimensions();
  const landscape = win.width > win.height;
  // Sunucu 4401/4404 kodlarını gönderir; bu yoklama yalnızca ağ/proxy kaynaklı 1006 kopmalarında
  // oturumun hâlâ var olup olmadığını HTTP'den (token'lı) kontrol eder.
  const probe = useCallback(async (): Promise<'ok' | 'gone' | 'auth'> => {
    try {
      const i = await request('GET', `/live/${encodeURIComponent(sessionId)}`, Info);
      return i.state === 'closed' || i.state === 'error' ? 'gone' : 'ok';
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return 'gone';
      if (e instanceof ApiError && e.status === 401) return 'auth';
      throw e;
    }
  }, [sessionId]);
  const sock = useLiveSocket(sessionId, true, probe);
  const { send } = sock;
  const { signOut } = useAuth();
  // 4401: token geçersiz -> giriş ekranına dön (korumalı Stack yönlendirir).
  useEffect(() => {
    if (sock.endCode === 4401) signOut({ remote: false }).catch(() => {});
  }, [sock.endCode, signOut]);
  const [stage, setStage] = useState<Size>({ width: 0, height: 0 });
  const [frame, setFrame] = useState<Size>({ width: 1280, height: 900 });
  const [fps, setFps] = useState(0);
  const [hasFrame, setHasFrame] = useState(false);
  const [secret, setSecret] = useState(info.kind === 'login');
  const [kbOpen, setKbOpen] = useState(false);
  const [echo, setEcho] = useState('');
  const [confirm, setConfirm] = useState(false);
  const [closing, setClosing] = useState(false);
  const [bannerOpen, setBannerOpen] = useState(true);
  const [dot, setDot] = useState<{ x: number; y: number; n: number } | null>(null);
  const input = useRef<React.ComponentRef<typeof TextInput>>(null);

  const state = sock.live?.state ?? info.state;
  const reason = sock.live ? sock.live.reason : info.reason;
  const applied = state === 'applied';

  // Başvuru algılandı: haptik + bilgi.
  const wasApplied = useRef(false);
  useEffect(() => {
    if (applied && !wasApplied.current) {
      wasApplied.current = true;
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
    }
  }, [applied]);

  // Ekran yönü: varsayılan dikey; kullanıcı yatay kilitleyebilir. Çıkışta dikeye döner.
  const [lockLandscape, setLockLandscape] = useState(false);
  useEffect(() => {
    if (Platform.OS === 'web') return;
    ScreenOrientation.lockAsync(lockLandscape ? ScreenOrientation.OrientationLock.LANDSCAPE : ScreenOrientation.OrientationLock.PORTRAIT_UP).catch(() => {});
  }, [lockLandscape]);
  useEffect(
    () => () => {
      if (Platform.OS !== 'web') ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.PORTRAIT_UP).catch(() => {});
    },
    [],
  );

  // --- geometri + yakınlaştırma -----------------------------------------------
  const rect = useMemo(() => fitRect(stage, frame), [stage, frame]);
  const zs = useSharedValue(1);
  const ztx = useSharedValue(0);
  const zty = useSharedValue(0);
  const zoomRef = useRef<Zoom>(NO_ZOOM);
  const [zoomed, setZoomed] = useState(false);
  const applyZoom = useCallback(
    (z: Zoom) => {
      const cz = clampZoom(z, stage);
      zoomRef.current = cz;
      zs.value = cz.scale;
      ztx.value = cz.tx;
      zty.value = cz.ty;
      setZoomed(cz.scale > 1.01);
    },
    [stage, zs, ztx, zty],
  );
  const resetZoom = useCallback(() => applyZoom(NO_ZOOM), [applyZoom]);
  const animStyle = useAnimatedStyle(() => ({ transform: [{ translateX: ztx.value }, { translateY: zty.value }, { scale: zs.value }] }));

  const onFrameSize = useCallback((s: Size) => {
    setFrame(s);
    setHasFrame(true);
  }, []);

  // --- hareketler ------------------------------------------------------------
  const scrollAcc = useRef(0);
  const scrollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const flushScroll = useCallback(() => {
    scrollTimer.current = null;
    const dy = scrollAcc.current;
    scrollAcc.current = 0;
    if (dy) send({ type: 'scroll', dy });
  }, [send]);

  const tapG = useTapGesture({
    runOnJS: true,
    maxDuration: 450, // uzun bas: hiçbir şey (sağ tık yok)
    maxDistance: 12,
    onActivate: (e) => {
      const p = mapTap(e.x, e.y, stage, frame, zoomRef.current);
      if (!p) return;
      if (send({ type: 'tap', x: p.x, y: p.y })) {
        tapHaptic();
        setDot((d) => ({ x: e.x, y: e.y, n: (d?.n ?? 0) + 1 }));
      }
    },
  });
  const scrollG = usePanGesture({
    runOnJS: true,
    maxPointers: 1,
    minDistance: 10,
    onUpdate: (e) => {
      scrollAcc.current += dragToScroll(e.changeY, stage, frame, zoomRef.current);
      if (!scrollTimer.current) scrollTimer.current = setTimeout(flushScroll, 60);
    },
    onDeactivate: () => flushScroll(),
  });
  const pinchG = usePinchGesture({
    runOnJS: true,
    onUpdate: (e) => {
      const z = zoomRef.current;
      const k = e.scaleChange;
      const fx = e.focalX - stage.width / 2;
      const fy = e.focalY - stage.height / 2;
      applyZoom({ scale: z.scale * k, tx: fx - (fx - z.tx) * k, ty: fy - (fy - z.ty) * k });
    },
  });
  const pan2G = usePanGesture({
    runOnJS: true,
    minPointers: 2,
    onUpdate: (e) => {
      const z = zoomRef.current;
      applyZoom({ scale: z.scale, tx: z.tx + e.changeX, ty: z.ty + e.changeY });
    },
  });
  const twoFinger = useSimultaneousGestures(pinchG, pan2G);
  const gesture = useExclusiveGestures(twoFinger, scrollG, tapG);

  useEffect(() => {
    if (!dot) return;
    const t = setTimeout(() => setDot(null), 450);
    return () => clearTimeout(t);
  }, [dot]);

  // --- klavye ---------------------------------------------------------------
  const [buf, setBuf] = useState(SENTINEL);
  const key = useCallback((k: LiveKey) => send({ type: 'key', key: k }), [send]);
  const onChangeText = (t: string) => {
    const d = diffInput(t);
    for (let i = 0; i < d.backspaces; i++) key('Backspace');
    if (d.text) {
      send({ type: 'text', value: d.text });
      setEcho((e) => (e + d.text).slice(-40));
    } else if (d.backspaces) setEcho((e) => e.slice(0, -1));
    setBuf(SENTINEL);
  };
  const openKeyboard = () => {
    if (kbOpen) {
      input.current?.blur();
      return;
    }
    setEcho('');
    input.current?.focus();
  };

  // --- masaüstü (web): fiziksel klavye, yapıştırma, fare tekerleği -------------------
  const stageRef = useRef<React.ComponentRef<typeof View>>(null);
  const isWeb = Platform.OS === 'web';
  useEffect(() => {
    if (!isWeb || typeof window === 'undefined') return;
    const typing = () => {
      const a = document.activeElement as HTMLElement | null;
      return !!a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA' || a.isContentEditable);
    };
    const onKey = (e: KeyboardEvent) => {
      if (typing() || confirm) return; // gizli yazma alanı ya da başka bir form odakta
      const m = keyEventToMsg(e);
      if (!m) return;
      e.preventDefault();
      if (send(m) && m.type === 'text') setEcho((x) => (x + m.value).slice(-40));
    };
    const onPaste = (e: ClipboardEvent) => {
      if (typing() || confirm) return;
      const t = e.clipboardData?.getData('text') ?? '';
      if (!t) return;
      e.preventDefault();
      send({ type: 'text', value: t });
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('paste', onPaste);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('paste', onPaste);
    };
  }, [isWeb, send, confirm]);
  useEffect(() => {
    if (!isWeb) return;
    const el = stageRef.current as unknown as HTMLElement | null;
    if (!el?.addEventListener) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      scrollAcc.current += dragToScroll(-wheelToDy(e.deltaY, e.deltaMode), stage, frame, zoomRef.current);
      if (!scrollTimer.current) scrollTimer.current = setTimeout(flushScroll, 60);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [isWeb, stage, frame, flushScroll]);

  async function closeSession() {
    setClosing(true);
    try {
      await request('DELETE', `/live/${encodeURIComponent(sessionId)}`, z.unknown());
    } catch {
      // zaten kapalı
    }
    sock.end();
    setClosing(false);
    setConfirm(false);
    router.back();
  }

  async function goToJob() {
    try {
      if (info.packet_id) {
        const p = await api.packets.get(info.packet_id);
        router.replace(`/ilan/${encodeURIComponent(p.job_id)}` as never);
        return;
      }
    } catch {
      // paket bulunamadı
    }
    router.back();
  }

  const stateText = STATE_TEXT[state] ? `${STATE_TEXT[state]}${reason ? ` · ${reason}` : ''}` : reason || state;
  const connColor = sock.conn === 'open' ? c.apply : sock.conn === 'ended' ? c.danger : c.maybe;
  const [title, body] = BANNER[info.kind];

  return (
    <View style={{ flex: 1, backgroundColor: '#0b1211' }}>
      <RouterStack.Screen options={{ headerShown: !landscape, title: info.kind === 'login' ? `Giriş · ${info.site || 'site'}` : 'Canlı görünüm' }} />

      {bannerOpen && !applied ? (
        <Pressable
          accessibilityRole="alert"
          accessibilityHint="Küçültmek için dokun"
          onPress={() => setBannerOpen(false)}
          style={[styles.banner, { backgroundColor: c.maybeBg, paddingTop: landscape ? insets.top + 4 : 8 }]}
        >
          <Ionicons name="hand-left" size={22} color={c.maybe} />
          <Text style={{ flex: 1, color: c.maybe, fontSize: font.small, lineHeight: 19 }} numberOfLines={landscape ? 1 : 3}>
            <Text style={{ fontWeight: '800' }}>{title} </Text>
            {body}
          </Text>
          <Ionicons name="chevron-up" size={18} color={c.maybe} />
        </Pressable>
      ) : null}

      {applied ? (
        <View style={{ padding: space.sm }}>
          <Notice kind="ok" action={<Button small kind="primary" icon="arrow-back" title="İlan sayfasına dön" onPress={goToJob} />}>
            Başvuru gönderildi olarak kaydedildi. Oturumu kapatabilirsin.
          </Notice>
        </View>
      ) : null}

      <Pressable onPress={() => setBannerOpen(true)} accessibilityRole="text" accessibilityLiveRegion="polite" style={styles.status}>
        <View style={[styles.connDot, { backgroundColor: connColor }]} />
        <Text style={styles.statusText} numberOfLines={1}>
          {`${CONN_TEXT[sock.conn]}${sock.conn === 'open' && fps ? ` · ${fps.toFixed(0)} kare/sn` : ''} · ${stateText}`}
        </Text>
        {sock.conn === 'ended' || sock.conn === 'retrying' ? (
          <Pressable accessibilityRole="button" onPress={sock.reconnect} hitSlop={8}>
            <Text style={[styles.statusText, { color: c.primary, fontWeight: '700' }]}>Yeniden bağlan</Text>
          </Pressable>
        ) : null}
      </Pressable>
      {sock.note ? <Text style={[styles.statusText, { paddingHorizontal: space.md, paddingBottom: 4 }]}>{sock.note}</Text> : null}

      <GestureDetector gesture={gesture}>
        <View ref={stageRef} style={{ flex: 1, overflow: 'hidden' }} onLayout={(e: LayoutChangeEvent) => setStage({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })} collapsable={false}>
          <Animated.View style={[StyleSheet.absoluteFill, animStyle]}>
            <FrameView subscribe={sock.onFrame} rect={rect} onSize={onFrameSize} onFps={setFps} />
          </Animated.View>
          {!hasFrame ? (
            <View style={[StyleSheet.absoluteFill, { alignItems: 'center', justifyContent: 'center', padding: space.xl }]} pointerEvents="none">
              <Text style={{ color: '#cbd5d3', textAlign: 'center' }}>{sock.conn === 'ended' ? sock.note || 'Bağlantı kapalı.' : 'Görüntü bekleniyor…'}</Text>
            </View>
          ) : null}
          {dot ? <View pointerEvents="none" style={[styles.dot, { left: dot.x - 14, top: dot.y - 14, borderColor: c.primary }]} /> : null}
          {zoomed ? (
            <Pressable accessibilityRole="button" accessibilityLabel="Yakınlaştırmayı sıfırla" onPress={resetZoom} style={[styles.fab, { backgroundColor: c.surface }]}>
              <Ionicons name="contract" size={20} color={c.text} />
            </Pressable>
          ) : null}
        </View>
      </GestureDetector>

      <TextInput
        ref={input}
        value={buf}
        onChangeText={onChangeText}
        onSubmitEditing={() => key('Enter')}
        submitBehavior="submit"
        onFocus={() => setKbOpen(true)}
        onBlur={() => setKbOpen(false)}
        secureTextEntry={secret}
        autoCorrect={false}
        autoCapitalize="none"
        autoComplete="off"
        importantForAutofill="no"
        spellCheck={false}
        keyboardType={secret ? 'default' : 'default'}
        caretHidden
        style={styles.hiddenInput}
        accessibilityLabel="Tarayıcıya yazılacak metin"
      />

      {kbOpen ? (
        <View style={[styles.echo, { backgroundColor: c.surface2 }]}>
          <Text style={{ color: c.muted, fontSize: font.tiny }}>Yazılan:</Text>
          <Text style={{ flex: 1, color: c.text, fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace' }} numberOfLines={1}>
            {secret ? '•'.repeat(Math.min(echo.length, 40)) : echo}
          </Text>
          <Pressable accessibilityRole="switch" accessibilityState={{ checked: secret }} accessibilityLabel="Gizli yazma" onPress={() => setSecret((s) => !s)} style={styles.secretBtn} hitSlop={6}>
            <Ionicons name={secret ? 'eye-off' : 'eye'} size={18} color={c.text} />
            <Text style={{ color: c.text, fontSize: font.tiny, fontWeight: '700' }}>{secret ? 'Gizli' : 'Açık'}</Text>
          </Pressable>
        </View>
      ) : null}

      <View style={[styles.bar, { backgroundColor: c.surface, borderColor: c.border, paddingBottom: Math.max(insets.bottom, 6) }]}>
        <ToolRow>
          <Tool icon="arrow-back" label="Geri" onPress={() => router.back()} />
          <Tool icon={kbOpen ? 'chevron-down-circle' : 'keypad'} label={kbOpen ? 'Klavyeyi kapat' : 'Klavye'} onPress={openKeyboard} accent />
          <Tool text="Tab" label="Tab" onPress={() => key('Tab')} />
          <Tool icon="return-down-back" label="Enter" onPress={() => key('Enter')} />
          <Tool icon="backspace-outline" label="Sil" onPress={() => key('Backspace')} />
          <Tool text="Esc" label="Esc" onPress={() => key('Escape')} />
          <Tool icon="arrow-down" label="Aşağı kaydır" onPress={() => send({ type: 'scroll', dy: 400 })} />
          <Tool icon="arrow-up" label="Yukarı kaydır" onPress={() => send({ type: 'scroll', dy: -300 })} />
          {kbOpen ? (
            <>
              <Tool icon="caret-back" label="Sol ok" onPress={() => key('ArrowLeft')} />
              <Tool icon="caret-forward" label="Sağ ok" onPress={() => key('ArrowRight')} />
            </>
          ) : null}
          {!isWeb ? <Tool icon={lockLandscape ? 'phone-portrait-outline' : 'phone-landscape-outline'} label={lockLandscape ? 'Dikey' : 'Yatay'} onPress={() => setLockLandscape((v) => !v)} /> : null}
          <Tool icon="close" label="Oturumu kapat" onPress={() => setConfirm(true)} danger />
        </ToolRow>
      </View>

      <ConfirmSheet
        visible={confirm}
        title="Oturumu kapat"
        text="Sunucudaki tarayıcı kapanır. Form gönderilmediyse yeniden başlatman gerekir."
        confirmLabel="Kapat"
        danger
        busy={closing}
        onConfirm={closeSession}
        onClose={() => setConfirm(false)}
      />
    </View>
  );
}

function ToolRow({ children }: { children: React.ReactNode }) {
  return <View style={styles.toolRow}>{children}</View>;
}

function Tool({ icon, text, label, onPress, danger, accent }: { icon?: React.ComponentProps<typeof Ionicons>['name']; text?: string; label: string; onPress: () => void; danger?: boolean; accent?: boolean }) {
  const { c } = useTheme();
  const color = danger ? c.danger : accent ? c.onPrimary : c.text;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={() => {
        tapHaptic();
        onPress();
      }}
      style={({ pressed }) => [styles.tool, { backgroundColor: accent ? c.primary : pressed ? c.surface2 : 'transparent', borderColor: c.border }]}
    >
      {icon ? <Ionicons name={icon} size={20} color={color} /> : <Text style={{ color, fontWeight: '800', fontSize: font.small }}>{text}</Text>}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  banner: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, paddingBottom: 8 },
  status: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, paddingVertical: 6, backgroundColor: '#111a19' },
  statusText: { flex: 1, color: '#cbd5d3', fontSize: font.tiny },
  connDot: { width: 8, height: 8, borderRadius: 4 },
  dot: { position: 'absolute', width: 28, height: 28, borderRadius: 14, borderWidth: 3, backgroundColor: 'rgba(45,212,191,0.25)' },
  fab: { position: 'absolute', right: 12, top: 12, width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center', elevation: 3 },
  hiddenInput: { position: 'absolute', width: 1, height: 1, opacity: 0, left: -10, bottom: 0 },
  echo: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, paddingVertical: 6 },
  secretBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, minHeight: 32, borderRadius: radius.pill },
  bar: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: 6, paddingHorizontal: 6 },
  toolRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 4, justifyContent: 'center' },
  tool: { minWidth: 44, minHeight: 44, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 8, borderWidth: StyleSheet.hairlineWidth },
});
