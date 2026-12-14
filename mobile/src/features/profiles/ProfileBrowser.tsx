/**
 * Site profili tarayıcısı (Android): profil düzenleme sayfası uygulama içinde açılır, motor `profile_fill` ile görünen
 * alanları doldurur ve CV'yi dosya alanına ekler. Motor hiçbir düğmeye basmaz; Kaydet'e kullanıcı basar.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { BackHandler, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import * as Clipboard from 'expo-clipboard';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { TphBrowserView, tphBrowserAvailable, type BridgeMessageEvent, type NavStateEvent, type TphBrowserHandle } from '../../../modules/tph-browser';
import { Button, Empty, IconButton, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { space, useTheme } from '@/theme';
import { ENGINE_SOURCE } from '@/features/browser/engine.generated';
import { browserApi, cvFileName, downloadCv } from '@/features/browser/api';
import { profilesApi } from './api';
import { CV_SCREEN } from './ProfilesScreen';
import {
  addResult,
  EMPTY_TALLY,
  fieldLabel,
  parseProfileMsg,
  PROFILE_URL,
  profileFillCmd,
  reasonLabel,
  resultLine,
  sectionsOf,
  SITE_LABEL,
  type FileBlob,
  type ProfilePack,
  type ProfileSite,
  type Tally,
} from './logic';

export default function ProfileBrowser({ site }: { site: ProfileSite }) {
  if (!tphBrowserAvailable) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: space.xl }}>
        <Empty icon="phone-portrait-outline" title="Uygulama içi tarayıcı bu sürümde yok">
          Uygulamayı güncelle.
        </Empty>
      </View>
    );
  }
  return <Browser site={site} />;
}

function Browser({ site }: { site: ProfileSite }) {
  const { c } = useTheme();
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const ref = useRef<TphBrowserHandle>(null);
  const [pack, setPack] = useState<ProfilePack | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [noCv, setNoCv] = useState(false);
  const [tally, setTally] = useState<Tally>(EMPTY_TALLY);
  const [ran, setRan] = useState(false);
  const [open, setOpen] = useState(false);
  const [nav, setNav] = useState<NavStateEvent | null>(null);
  const [engineErr, setEngineErr] = useState<string | null>(null);

  const cmdRef = useRef<string | null>(null);
  const framesRef = useRef<Set<string>>(new Set());
  const waitingRef = useRef<Set<string>>(new Set());
  const loadingRef = useRef(false);

  const fill = useCallback((frameId: string) => {
    const cmd = cmdRef.current;
    if (!cmd) {
      waitingRef.current.add(frameId);
      return;
    }
    ref.current?.postToFrame(frameId, cmd).catch(() => {});
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      const [r, pr] = await Promise.all([profilesApi.get(site), browserApi.profile()]);
      if (!alive) return;
      if (!r.ok) {
        setNote(r.status === 404 ? 'Önce Hazırla.' : 'Paket alınamadı.');
        return;
      }
      const files: FileBlob[] = [];
      if (r.data.cv.available && r.data.cv.url) {
        const b64 = await downloadCv(r.data.cv.url);
        if (!alive) return;
        if (b64) files.push({ kind: 'cv', name: cvFileName(pr.ok ? pr.data : {}), mime: 'application/pdf', base64: b64 });
        else setNote('CV indirilemedi. Dosyayı kendin seç.');
      } else setNoCv(true);
      setPack(r.data);
      cmdRef.current = profileFillCmd(site, r.data, files);
      const waiting = [...waitingRef.current];
      waitingRef.current.clear();
      waiting.forEach(fill);
    })();
    return () => {
      alive = false;
    };
  }, [site, fill]);

  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (nav?.canGoBack) {
        ref.current?.goBack().catch(() => {});
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [nav?.canGoBack]);

  const onBridgeMessage = useCallback(
    (e: { nativeEvent: BridgeMessageEvent }) => {
      const ev = e.nativeEvent;
      const m = parseProfileMsg(ev.data);
      if (!m) return;
      if (m.type === 'hello') {
        const first = !framesRef.current.has(ev.frameId);
        framesRef.current.add(ev.frameId);
        // Sayfa yüklendi (ana çerçeve ilk selam) ya da kullanıcı bir düzenleme formu açtı.
        if (m.hasForm || (first && ev.isMainFrame)) fill(ev.frameId);
      } else if (m.type === 'profile_result') {
        setRan(true);
        setTally((t) => addResult(t, m.result));
      } else setEngineErr(m.message || 'Doldurma motoru bir hata bildirdi.');
    },
    [fill],
  );

  const onNavState = useCallback((e: { nativeEvent: NavStateEvent }) => {
    const n = e.nativeEvent;
    if (n.loading && !loadingRef.current) {
      framesRef.current = new Set();
      setTally(EMPTY_TALLY);
      setRan(false);
      setEngineErr(null);
    }
    loadingRef.current = n.loading;
    setNav(n);
  }, []);

  const fillAll = () => {
    const ids = [...framesRef.current];
    if (!ids.length) return toast('Sayfa yükleniyor.');
    ids.forEach(fill);
  };

  const copy = async (label: string, text: string) => {
    await Clipboard.setStringAsync(text);
    toast(`${label} kopyalandı.`);
  };

  const close = () => (router.canGoBack() ? router.back() : router.replace('/site-profilleri' as never));
  const skills = pack ? sectionsOf(site, pack.fields).skills : [];

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <RouterStack.Screen
        options={{
          title: nav?.title || SITE_LABEL[site],
          gestureEnabled: false,
          headerRight: () => (
            <Row gap={0}>
              <IconButton icon="arrow-back" label="Geri" disabled={!nav?.canGoBack} onPress={() => void ref.current?.goBack()} />
              <IconButton icon="refresh" label="Yenile" onPress={() => void ref.current?.reload()} />
              <IconButton icon="close" label="Kapat" onPress={close} />
            </Row>
          ),
        }}
      />
      {nav?.loading ? <View style={{ height: 2, width: `${Math.max(5, nav.progress)}%`, backgroundColor: c.primary }} /> : null}
      <View style={{ flex: 1 }}>
        <TphBrowserView
          ref={ref}
          style={{ flex: 1 }}
          url={PROFILE_URL[site]}
          engineScript={ENGINE_SOURCE}
          debuggingEnabled={__DEV__}
          onBridgeMessage={onBridgeMessage}
          onNavState={onNavState}
        />
        <View style={{ position: 'absolute', right: space.md, bottom: space.md }}>
          <Button small kind="primary" icon="color-wand-outline" title="Profili doldur" disabled={!pack} onPress={fillAll} testID="profile-fill" />
        </View>
      </View>
      <View style={{ backgroundColor: c.bg, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingBottom: insets.bottom, maxHeight: open ? '50%' : undefined }}>
        {note || noCv || engineErr ? (
          <View style={{ paddingHorizontal: space.md, paddingTop: space.sm, gap: space.xs }}>
            {engineErr ? <Txt variant="small" color="danger" numberOfLines={1}>{engineErr}</Txt> : null}
            {note ? <Txt variant="small" muted>{note}</Txt> : null}
            {noCv ? (
              <Row>
                <Txt variant="small" style={{ flex: 1 }}>Önce CV oluştur.</Txt>
                <Button small kind="ghost" title="CV ekranı" onPress={() => router.push(CV_SCREEN)} />
              </Row>
            ) : null}
          </View>
        ) : null}
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Atlanan alanlar"
          onPress={() => setOpen((o) => !o)}
          style={{ flexDirection: 'row', alignItems: 'center', padding: space.md, gap: space.sm }}
          testID="profile-result"
        >
          <Txt weight="600" numberOfLines={1} style={{ flex: 1 }}>
            {ran ? resultLine(tally.filled.length) : 'Düzenleme formunu aç.'}
          </Txt>
          {tally.skipped.length ? <Txt variant="small" muted>{`${tally.skipped.length} atlandı`}</Txt> : null}
          {tally.skipped.length ? <Ionicons name={open ? 'chevron-down' : 'chevron-up'} size={20} color={c.muted} /> : null}
        </Pressable>
        {open && tally.skipped.length ? (
          <ScrollView contentContainerStyle={{ paddingHorizontal: space.md, paddingBottom: space.md, gap: space.xs }}>
            {tally.skipped.map((x) => (
              <Row key={x.field}>
                <Txt variant="small" style={{ flex: 1 }}>{`${fieldLabel(x.field)}: ${reasonLabel(x.reason)}`}</Txt>
                {x.reason === 'tek_tek_ekle' && skills.length ? (
                  <Button small kind="ghost" title="Kopyala" onPress={() => copy('Beceriler', skills.join(', '))} />
                ) : null}
              </Row>
            ))}
          </ScrollView>
        ) : null}
      </View>
    </View>
  );
}
