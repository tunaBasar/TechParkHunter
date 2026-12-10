/**
 * Uygulama içi tarayıcı (Android): ilan başvuru sayfası yerel TphBrowserView'da açılır, doldurma motoru
 * her çerçeveye (iframe dahil) konur, motor formu doldurur; Gönder'e kullanıcı basar. Motor Gönder'e basmaz
 * (tek istisna: kullanıcının onayladığı LinkedIn Easy Apply). Bütün mesajlar Zod ile doğrulanır.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { ActivityIndicator, BackHandler, Keyboard, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Stack as RouterStack, router } from 'expo-router';
import * as Clipboard from 'expo-clipboard';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import {
  TphBrowserView,
  tphBrowserAvailable,
  type BridgeMessageEvent,
  type EngineMode,
  type NavStateEvent,
  type TphBrowserHandle,
} from '../../../modules/tph-browser';
import { Button, Empty, IconButton, Notice, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { radius, space, useTheme } from '@/theme';
import { loadErrorText } from '@/features/weblogin/nav';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import { useAiName } from '@/lib/ai';
import { ENGINE_SOURCE } from './engine.generated';
import { encodeCmd, parseEngineMsg, type FieldInfo, type FileBlob, type FillCmd, type FillContext } from './protocol';
import { kbLayout, useKeyboardInset } from './keyboardInset';
import { batchOption, batchSubmitCmd, coverLetterFile, kbStep, markFillSent, pendingFills, resetFills, route, statusLine, totals, type Frames, type KbArm, type RouteAction, type Status } from './bridge';
import { eaReduce, type EaState } from './easyApply';
import { browserApi, cvFileName, downloadCv } from './api';

/** Toplu başvuru partisinde tarayıcının ebeveyne bildirdikleri. */
export type BatchBrowserEvent =
  /** submitting: batch_submit motora gitti mi (fill-context.batch + otomatik + token). */
  | { t: 'complete'; ok: boolean; blockers: string[]; submitting: boolean }
  | { t: 'submit_result'; ok: boolean; reason: string | null }
  | { t: 'submitted' };

/** Parti kipi. Parti bilgisi ve token fill-context.batch'ten gelir; burada yalnız olay geri çağrısı. */
export type BatchMode = {
  onEvent: (e: BatchBrowserEvent) => void;
  /** Artınca (ör. "Ön yazı yaz" bitti) bağlam yeniden alınır ve form yeniden doldurulur. */
  refill?: number;
};

export type BrowserParams = { jobId?: string; url?: string; batch?: BatchMode };

type Payload = Omit<FillCmd, 'v' | 'type'>;
type Done = { duplicate: boolean; via: 'in_app' | 'easy_apply'; error?: string };

/** Form yok kararı için bekleme: geç yüklenen iframe formları bu sürede gelir. */
export const NO_FORM_DELAY_MS = 3000;

export const TOP_ONLY_TEXT = 'WebView eski, iframe içindeki formlar doldurulmaz.';

export default function BrowserScreen({ jobId, url, batch }: BrowserParams) {
  if (!tphBrowserAvailable) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: space.xl }}>
        <Empty icon="phone-portrait-outline" title="Uygulama içi tarayıcı bu sürümde yok">
          Uygulamayı güncelle.
        </Empty>
      </View>
    );
  }
  // Aynı rota yeni parametrelerle açılırsa (bildirim/derin bağlantı) baştan kurulur.
  return <Browser key={`${jobId ?? ''}|${url ?? ''}`} jobId={jobId} url={url} batch={batch} />;
}

function Browser({ jobId, url, batch }: BrowserParams) {
  const { c } = useTheme();
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const ref = useRef<TphBrowserHandle>(null);
  const rootRef = useRef<React.ComponentRef<typeof View>>(null);
  const kb = kbLayout(useKeyboardInset(rootRef, () => void ref.current?.scrollFocusedIntoView().catch(() => {})));

  const [ctx, setCtx] = useState<FillContext | null>(null);
  const [ctxMissing, setCtxMissing] = useState(false);
  const [startUrl, setStartUrl] = useState<string | null>(url ?? null);
  const [prepNote, setPrepNote] = useState<string | null>(null);
  const [nav, setNav] = useState<NavStateEvent | null>(null);
  const [mode, setMode] = useState<EngineMode>('full');
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [desktop, setDesktop] = useState(false);
  const [frames, setFrames] = useState<Frames>({});
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [engineErr, setEngineErr] = useState<string | null>(null);
  const [ea, eaDispatch] = useReducer(eaReduce, { k: 'idle' } as EaState);
  const [packetWait, setPacketWait] = useState<'idle' | 'waiting' | 'ready' | 'failed'>('idle');
  const ai = useAiName();
  const [asking, setAsking] = useState(0);
  const kbRef = useRef<KbArm>(new Set());

  const framesRef = useRef<Frames>({});
  const payloadRef = useRef<Payload | null>(null);
  const eaRef = useRef<EaState>(ea);
  eaRef.current = ea;
  const observedRef = useRef(false);
  const loadingRef = useRef(false);
  const ctxRef = useRef<FillContext | null>(null);
  const batchRef = useRef<BatchMode | undefined>(batch);
  batchRef.current = batch;
  const batchSentRef = useRef(false);

  const setFramesBoth = (f: Frames) => {
    framesRef.current = f;
    setFrames(f);
  };

  const post = useCallback((frameId: string, cmd: Parameters<typeof encodeCmd>[0]) => {
    ref.current?.postToFrame(frameId, encodeCmd(cmd)).catch(() => {});
  }, []);

  const sendFill = useCallback(
    (frameId: string) => {
      const p = payloadRef.current;
      if (!p) return;
      kbRef.current = kbStep(kbRef.current, { t: 'fill_sent', frameId }).armed;
      post(frameId, { v: 1, type: 'fill', ...p });
    },
    [post],
  );

  // --- açılış: bağlam, profil, CV -----------------------------------------------------------
  useEffect(() => {
    let alive = true;
    (async () => {
      const [cr, pr] = await Promise.all([jobId ? browserApi.fillContext(jobId) : Promise.resolve(null), browserApi.profile()]);
      if (!alive) return;
      let context: FillContext | null = null;
      const notes: string[] = [];
      if (cr && cr.ok) context = cr.data;
      else if (cr && !cr.ok) {
        setCtxMissing(true);
        notes.push(cr.status === 404 ? 'Sunucu doldurma bağlamı vermedi, paket cevapları yok.' : 'Başvuru paketi alınamadı, paket cevapları yok.');
      }
      const profile = pr.ok ? pr.data : {};
      if (!pr.ok) notes.push('Başvuran bilgileri alınamadı; yalnız kayıtlı cevaplar kullanılacak.');
      ctxRef.current = context;
      setCtx(context);
      if (!url) {
        const u = context?.job.apply_url || context?.job.url || null;
        setStartUrl(u && /^https?:\/\//i.test(u) ? u : null);
      }
      const files: FileBlob[] = [];
      const cv = context?.packet?.cv_url;
      if (cv) {
        const b64 = await downloadCv(cv);
        if (!alive) return;
        if (b64) files.push({ kind: 'cv', name: cvFileName(profile), mime: 'application/pdf', base64: b64 });
        else notes.push('CV indirilemedi. Dosya alanını kendin seç.');
      }
      payloadRef.current = {
        profile,
        packet: context?.packet ?? null,
        files,
        saved_answers: (context?.saved_answers ?? []).map((s) => ({ question: s.question, value: s.value })),
        options: { easy_apply: !!context?.easy_apply.enabled, ...(batchRef.current ? batchOption(context) : {}) },
      };
      setPrepNote(notes.length ? notes.join(' ') : null);
      if (jobId && !context?.packet?.cv_url) setPacketWait('waiting');
      // Yük hazır olmadan form bulan çerçeveler.
      const ids = pendingFills(framesRef.current);
      if (ids.length) {
        setFramesBoth(markFillSent(framesRef.current, ids));
        ids.forEach(sendFill);
      }
    })();
    return () => {
      alive = false;
    };
  }, [jobId, url, sendFill]);

  // --- CV hazırlanıyorsa bekle, hazır olunca forma ekle ----------------------------------------
  useEffect(() => {
    if (packetWait !== 'waiting' || !jobId) return;
    let alive = true;
    let started = false;
    const t0 = Date.now();
    const tick = async () => {
      if (!alive) return;
      try {
        const pk = await api.packets.forJob(jobId);
        if (pk.status === 'failed') return setPacketWait('failed');
        if (pk.status !== 'ready' && pk.status !== 'applied') return;
        const cr = await browserApi.fillContext(jobId);
        if (!alive || !cr.ok) return;
        const context = cr.data;
        ctxRef.current = context;
        setCtx(context);
        const prev = payloadRef.current;
        const files: FileBlob[] = (prev?.files ?? []).filter((f) => f.kind !== 'cv');
        const cv = context.packet?.cv_url;
        if (cv) {
          const b64 = await downloadCv(cv);
          if (!alive) return;
          if (b64) files.push({ kind: 'cv', name: cvFileName(prev?.profile ?? {}), mime: 'application/pdf', base64: b64 });
        }
        payloadRef.current = { profile: prev?.profile ?? {}, packet: context.packet ?? null, files, saved_answers: prev?.saved_answers ?? [], options: prev?.options ?? { easy_apply: false } };
        const next = resetFills(framesRef.current);
        const ids = pendingFills(next);
        setFramesBoth(markFillSent(next, ids));
        ids.forEach(sendFill);
        setPacketWait('ready');
        toast(ids.length ? 'CV ve ön yazı forma eklendi' : 'CV ve ön yazı hazır');
      } catch (e) {
        if (e instanceof ApiError && e.status === 404 && !started) {
          started = true;
          api.packets.create(jobId).catch(() => setPacketWait('failed'));
        }
      }
      if (Date.now() - t0 > 8 * 60_000) setPacketWait('failed');
    };
    void tick();
    const id = setInterval(tick, 3000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [packetWait, jobId, sendFill, toast]);

  // --- parti: ön yazı üretildi, paketi yeniden al ve formu yeniden doldur ------------------------
  const refill = batch?.refill ?? 0;
  useEffect(() => {
    if (!refill || !jobId) return;
    let alive = true;
    (async () => {
      const cr = await browserApi.fillContext(jobId);
      if (!alive || !cr.ok) return;
      const context = cr.data;
      ctxRef.current = context;
      setCtx(context);
      const prev = payloadRef.current;
      const files: FileBlob[] = (prev?.files ?? []).filter((f) => f.kind !== 'cover_letter');
      const cl = coverLetterFile(context.packet?.cover_letter, cvFileName(prev?.profile ?? {}));
      if (cl) files.push(cl);
      payloadRef.current = {
        profile: prev?.profile ?? {},
        packet: context.packet ?? null,
        files,
        saved_answers: prev?.saved_answers ?? [],
        options: { ...(prev?.options ?? { easy_apply: false }), ...(batchRef.current ? batchOption(context) : {}) },
      };
      const next = resetFills(framesRef.current);
      const ids = pendingFills(next);
      setFramesBoth(markFillSent(next, ids));
      ids.forEach(sendFill);
    })();
    return () => {
      alive = false;
    };
  }, [refill, jobId, sendFill]);

  // --- geri tuşu WebView geçmişinde ---------------------------------------------------------
  const canBackRef = useRef(false);
  canBackRef.current = !!nav?.canGoBack;
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (canBackRef.current) {
        ref.current?.goBack().catch(() => {});
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, []);

  // --- motor mesajları -------------------------------------------------------------------------
  const handleAction = useCallback(
    async (a: RouteAction) => {
      const job = ctxRef.current?.job;
      switch (a.kind) {
        case 'send_fill':
          sendFill(a.frameId);
          return;
        case 'ask_answers': {
          setAsking((n) => n + a.items.length);
          const r = await browserApi.answers({
            job_id: jobId,
            url: framesRef.current[a.frameId]?.url ?? '',
            lang: ctxRef.current?.packet?.lang === 'tr' || ctxRef.current?.packet?.lang === 'en' ? (ctxRef.current.packet.lang as 'tr' | 'en') : undefined,
            questions: a.items.map(({ key, label, type, required, options }) => ({ key, label, type, required, ...(options ? { options } : {}) })),
          });
          const items = r.ok
            ? a.items.map((q) => ({ key: q.key, value: r.data.answers.find((x) => x.key === q.key)?.value ?? null }))
            : a.items.map((q) => ({ key: q.key, value: null }));
          post(a.frameId, { v: 1, type: 'answers', items });
          setAsking((n) => Math.max(0, n - a.items.length));
          return;
        }
        case 'submit_observed': {
          if (observedRef.current) return;
          observedRef.current = true;
          const m = a.msg;
          const r = await browserApi.observed({
            ...(jobId ? { job_id: jobId } : {}),
            url: m.url,
            ...(job?.company ? { company: job.company } : {}),
            ...(job?.title ? { title: job.title } : {}),
            ...(m.ats ? { ats: m.ats } : {}),
            evidence: m.evidence,
            via: 'in_app',
          });
          if (m.edited.length) {
            const s = await browserApi.saveAnswers(m.edited);
            if (s.ok) toast(`${m.edited.length} cevap kayıtlı cevaplara eklendi.`);
          }
          batchRef.current?.onEvent({ t: 'submitted' });
          setDone(r.ok ? { duplicate: r.data.duplicate, via: 'in_app' } : { duplicate: false, via: 'in_app', error: r.status === 404 ? 'Sunucu başvuruyu kaydetmeyi desteklemiyor. İlanda "Başvurdum" ile işaretle.' : 'Başvuru sunucuya kaydedilemedi. İlanda "Başvurdum" ile işaretle.' });
          return;
        }
        case 'easy_apply_ready':
          eaDispatch({ t: 'ready', frameId: a.frameId, hash: a.msg.snapshot_hash, summary: a.msg.summary, url: framesRef.current[a.frameId]?.url ?? '' });
          return;
        case 'easy_apply_invalidated':
          eaDispatch({ t: 'page_changed' });
          return;
        case 'easy_apply_result': {
          const s = eaRef.current;
          eaDispatch({ t: 'result', ok: a.ok, reason: a.reason });
          if (s.k === 'submitting') {
            await browserApi.approvalResult(s.approvalId, { snapshot_hash: s.hash, ok: a.ok, ...(a.reason ? { reason: a.reason } : {}) });
            if (a.ok) {
              observedRef.current = true;
              batchRef.current?.onEvent({ t: 'submitted' });
              setDone({ duplicate: false, via: 'easy_apply' });
            }
          }
          return;
        }
        case 'fill_complete': {
          const b = batchRef.current;
          if (!b) return;
          const cmd = batchSentRef.current || observedRef.current ? null : batchSubmitCmd(ctxRef.current, jobId, a.ok);
          if (cmd) {
            batchSentRef.current = true;
            post(a.frameId, cmd);
          }
          b.onEvent({ t: 'complete', ok: a.ok, blockers: a.blockers, submitting: !!cmd || (a.ok && batchSentRef.current) });
          return;
        }
        case 'batch_submit_result':
          // Başarıda motor ardından submit_observed yollar; kayıt (/applications/observed) orada yapılır.
          batchRef.current?.onEvent({ t: 'submit_result', ok: a.ok, reason: a.reason });
          return;
        case 'error':
          setEngineErr(a.message || 'Doldurma motoru bir hata bildirdi.');
          return;
      }
    },
    [jobId, post, sendFill, toast],
  );

  const onBridgeMessage = useCallback(
    (e: { nativeEvent: BridgeMessageEvent }) => {
      const ev = e.nativeEvent;
      const msg = parseEngineMsg(ev.data);
      if (!msg) return;
      // Yalnız uygulamanın fill isteğinden sonraki ilk sonuç klavyeyi kapatır; kullanıcı dokunduysa hiç.
      const kb = kbStep(kbRef.current, { t: 'msg', frameId: ev.frameId, type: msg.type });
      kbRef.current = kb.armed;
      if (kb.dismiss) {
        Keyboard.dismiss();
        ref.current?.hideKeyboard().catch(() => {});
      }
      const { frames: next, actions } = route(framesRef.current, ev, msg, payloadRef.current !== null);
      if (next !== framesRef.current) setFramesBoth(next);
      actions.forEach((a) => void handleAction(a));
    },
    [handleAction],
  );

  const onNavState = useCallback((e: { nativeEvent: NavStateEvent }) => {
    const n = e.nativeEvent;
    if (n.loading && !loadingRef.current) {
      // Ana çerçevede yeni belge: eski çerçeveler geçersiz, Easy Apply kartı geçersiz.
      setFramesBoth({});
      kbRef.current = new Set();
      setAsking(0);
      eaDispatch({ t: 'page_changed' });
      setLoadErr(null);
    }
    loadingRef.current = n.loading;
    setMode(n.engineMode);
    setNav(n);
  }, []);

  // --- Easy Apply onayı -----------------------------------------------------------------------
  const approve = async () => {
    const s = eaRef.current;
    if (s.k !== 'ready') return;
    eaDispatch({ t: 'approve' });
    const job = ctxRef.current?.job;
    const r = await browserApi.approve({
      ...(jobId ? { job_id: jobId } : {}),
      url: s.url || nav?.url || '',
      ...(s.summary.company || job?.company ? { company: (s.summary.company || job?.company) as string } : {}),
      ...(s.summary.title || job?.title ? { title: (s.summary.title || job?.title) as string } : {}),
      snapshot_hash: s.hash,
    });
    if (!r.ok) {
      eaDispatch({ t: 'approve_failed', status: r.status, detail: r.detail, retryAfter: r.retryAfter });
      return;
    }
    if (eaRef.current.k !== 'approving') {
      // Kart bu arada geçersiz oldu: onayı kullanmadan kapat.
      void browserApi.approvalResult(r.data.approval_id, { snapshot_hash: s.hash, ok: false, reason: 'changed' });
      return;
    }
    eaDispatch({ t: 'approved', approvalId: r.data.approval_id, expiresAt: r.data.expires_at });
    post(s.frameId, { v: 1, type: 'easy_apply_submit', approval_id: r.data.approval_id, snapshot_hash: s.hash, expires_at: r.data.expires_at });
  };

  const backToJob = () => {
    if (router.canGoBack()) router.back();
    else if (jobId) router.replace({ pathname: '/ilan/[id]', params: { id: jobId } });
    else router.replace('/');
  };

  const t = totals(frames);
  const title = nav?.title || ctx?.job.title || 'Tarayıcı';

  if (!startUrl) {
    const waiting = !!jobId && !ctx && !ctxMissing;
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: space.xl, backgroundColor: c.bg }}>
        <RouterStack.Screen options={{ title: 'Tarayıcı', gestureEnabled: false }} />
        {waiting ? (
          <Row style={{ justifyContent: 'center' }}>
            <ActivityIndicator size="small" color={c.primary} />
            <Txt muted>Başvuru sayfası hazırlanıyor</Txt>
          </Row>
        ) : (
          <Empty icon="link-outline" title="Açılacak başvuru adresi yok" action={<Button title="Geri dön" onPress={backToJob} />}>
          </Empty>
        )}
      </View>
    );
  }

  return (
    <View ref={rootRef} testID="browser-root" style={{ flex: 1, backgroundColor: c.bg, paddingBottom: kb.paddingBottom }}>
      <RouterStack.Screen
        options={{
          title,
          gestureEnabled: false,
          headerRight: () => (
            <Row gap={0}>
              <IconButton icon="arrow-back" label="Geri" disabled={!nav?.canGoBack} onPress={() => void ref.current?.goBack()} />
              <IconButton icon="refresh" label="Yenile" onPress={() => void ref.current?.reload()} />
              <IconButton icon={desktop ? 'phone-portrait-outline' : 'desktop-outline'} label={desktop ? 'Mobil görünüm' : 'Masaüstü görünümü'} onPress={() => setDesktop((d) => !d)} />
              <IconButton icon="close" label="Kapat" onPress={backToJob} />
            </Row>
          ),
        }}
      />
      {nav?.loading ? <View style={{ height: 2, width: `${Math.max(5, nav.progress)}%`, backgroundColor: c.primary }} /> : null}
      {mode === 'top_only' ? <Banner kind="warn" text={TOP_ONLY_TEXT} /> : null}
      {loadErr ? <Banner kind="err" text={loadErr} action={<Button small title="Yeniden yükle" icon="refresh" onPress={() => void ref.current?.reload()} />} /> : null}
      {blocked ? <Banner kind="info" text={blocked} onClose={() => setBlocked(null)} /> : null}

      <View style={{ flex: 1 }}>
        <TphBrowserView
          ref={ref}
          style={{ flex: 1 }}
          url={startUrl}
          engineScript={ENGINE_SOURCE}
          desktopMode={desktop}
          debuggingEnabled={__DEV__}
          onBridgeMessage={onBridgeMessage}
          onNavState={onNavState}
          onEngineMode={(e) => setMode(e.nativeEvent.mode)}
          onLoadError={(e) => setLoadErr(loadErrorText(e.nativeEvent.description, e.nativeEvent.status))}
          onBlocked={(e) =>
            setBlocked(e.nativeEvent.reason === 'app' ? 'Site uygulama mağazasını açmak istedi, engellendi.' : 'Site başka bir uygulamayı açmak istedi, engellendi.')
          }
        />
        {ea.k !== 'idle' ? <EaCard ea={ea} onApprove={approve} onCancel={() => eaDispatch({ t: 'cancel' })} /> : null}
      </View>

      {kb.panelHidden || (batch && done) ? null : <Panel
        open={open}
        setOpen={setOpen}
        totals={t}
        ctx={ctx}
        prepNote={prepNote}
        engineErr={engineErr}
        done={done}
        onBack={backToJob}
        bottom={insets.bottom}
        packetWait={packetWait}
        ai={ai}
        asking={asking}
        loading={!!nav?.loading}
        onOpenLink={(href) => ref.current?.loadUrl(href).catch(() => {})}
        copy={async (label, text) => {
          await Clipboard.setStringAsync(text);
          toast(`${label} kopyalandı.`);
        }}
      />}
    </View>
  );
}

function Banner({ kind, text, action, onClose }: { kind: 'info' | 'warn' | 'err'; text: string; action?: React.ReactNode; onClose?: () => void }) {
  return (
    <View style={{ paddingHorizontal: space.sm, paddingTop: space.xs }}>
      <Notice kind={kind} action={action ?? (onClose ? <Button small kind="ghost" title="Tamam" onPress={onClose} /> : undefined)}>
        {text}
      </Notice>
    </View>
  );
}

function EaCard({ ea, onApprove, onCancel }: { ea: EaState; onApprove: () => void; onCancel: () => void }) {
  const { c } = useTheme();
  const box = { position: 'absolute' as const, left: space.md, right: space.md, bottom: space.md, padding: space.lg, gap: space.sm, borderRadius: radius.md, borderWidth: 1, borderColor: c.text, backgroundColor: c.bg };
  if (ea.k === 'ready' || ea.k === 'approving' || ea.k === 'submitting') {
    const s = ea.summary;
    return (
      <View style={box} testID="ea-card">
        <Txt variant="title">Başvuru gönderilsin mi?</Txt>
        <Txt>{[s.company, s.title].filter(Boolean).join(', ') || 'LinkedIn Easy Apply'}</Txt>
        <Txt muted variant="small">
          {s.steps} adım, {s.fields_filled} alan dolu{s.cv_file ? `, CV ${s.cv_file}` : ''}
        </Txt>
        <Row>
          <Button kind="primary" title={ea.k === 'submitting' ? 'Gönderiliyor' : 'Onayla ve gönder'} busy={ea.k !== 'ready'} onPress={onApprove} style={{ flex: 1 }} />
          <Button kind="ghost" title="Vazgeç" disabled={ea.k === 'submitting'} onPress={onCancel} />
        </Row>
      </View>
    );
  }
  if (ea.k === 'idle') return null;
  const kind = ea.k === 'done' && ea.ok ? 'ok' : ea.k === 'invalid' ? 'warn' : 'err';
  return (
    <View style={[box, { padding: space.sm }]} testID="ea-card">
      <Notice kind={kind} action={<Button small kind="ghost" title="Kapat" onPress={onCancel} />}>
        {ea.text}
      </Notice>
    </View>
  );
}

function Panel({
  open,
  setOpen,
  totals: t,
  ctx,
  prepNote,
  engineErr,
  done,
  onBack,
  bottom,
  copy,
  packetWait,
  ai,
  asking,
  loading,
  onOpenLink,
}: {
  asking: number;
  packetWait: 'idle' | 'waiting' | 'ready' | 'failed';
  ai: string;
  loading: boolean;
  onOpenLink: (href: string) => void;
  open: boolean;
  setOpen: (f: (o: boolean) => boolean) => void;
  totals: ReturnType<typeof totals>;
  ctx: FillContext | null;
  prepNote: string | null;
  engineErr: string | null;
  done: Done | null;
  onBack: () => void;
  bottom: number;
  copy: (label: string, text: string) => void;
}) {
  const { c } = useTheme();
  const packet = ctx?.packet;
  const answers = (packet?.answers ?? []).filter((a) => a.answer);
  const candidate = t.frames === 0 && t.seen > 0 && !loading;
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    setSettled(false);
    if (!candidate) return;
    const id = setTimeout(() => setSettled(true), NO_FORM_DELAY_MS);
    return () => clearTimeout(id);
  }, [candidate]);
  const noForm = candidate && settled;
  if (done) {
    return (
      <View style={{ padding: space.md, paddingBottom: space.md + bottom, gap: space.sm, backgroundColor: c.bg, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
        <Notice kind={done.error ? 'warn' : 'ok'}>
          {done.error ?? (done.duplicate ? 'Zaten başvuruldu' : done.via === 'easy_apply' ? 'Easy Apply başvurusu kaydedildi' : 'Başvuru kaydedildi')}
        </Notice>
        <Button kind="primary" icon="arrow-back" title="İlana dön" onPress={onBack} />
      </View>
    );
  }
  const status = statusLine({ totals: t, noForm, asking, packetWait, ai, error: engineErr, loading });
  return (
    <View style={{ backgroundColor: c.bg, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingBottom: bottom, maxHeight: open ? '55%' : undefined }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, paddingTop: space.sm }} testID="submit-strip">
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c.maybe }} />
        <Txt variant="small" weight="500" style={{ flex: 1 }}>
          Gönder'e sen bas
        </Txt>
      </View>
      {packetWait === 'failed' ? (
        <Txt variant="small" color="danger" style={{ paddingHorizontal: space.md, paddingTop: space.sm }}>
          CV hazırlanamadı. Dosya alanını kendin seç.
        </Txt>
      ) : null}
      {noForm ? (
        <View style={{ paddingHorizontal: space.md, paddingTop: space.sm, gap: space.sm }} testID="no-form">
          {t.openLinks[0] ? (
            <Button small kind="primary" title="Başvuru sayfasını aç" onPress={() => onOpenLink(t.openLinks[0].href)} />
          ) : (
            <Txt variant="small" muted>Sayfadaki başvuru düğmesine bas.</Txt>
          )}
        </View>
      ) : null}
      <Pressable accessibilityRole="button" accessibilityLabel="Doldurma paneli" onPress={() => setOpen((o) => !o)} style={{ flexDirection: 'row', alignItems: 'center', padding: space.md, gap: space.sm }}>
        <StatusText status={status} />
        <Ionicons name={open ? 'chevron-down' : 'chevron-up'} size={20} color={c.muted} />
      </Pressable>
      {open ? (
        <ScrollView contentContainerStyle={{ paddingHorizontal: space.md, paddingBottom: space.md, gap: space.sm }}>
          {prepNote ? <Notice kind="info">{prepNote}</Notice> : null}
          {engineErr ? <Notice kind="err">{engineErr}</Notice> : null}
          {t.filesFailed ? <Notice kind="warn">{`${t.filesFailed} dosya eklenemedi. Alanı kendin seç.`}</Notice> : null}
          {t.missingItems.length ? (
            <View style={{ gap: space.xs }}>
              <Txt weight="600">Eksik alanlar</Txt>
              <Txt variant="small" muted>
                Sarı çerçeveli
              </Txt>
              {t.missingItems.map((m) => (
                <Txt key={`${m.frameId}:${m.key}`} variant="small">
                  {m.label || m.key}
                  {m.required ? ', zorunlu' : ''}
                </Txt>
              ))}
            </View>
          ) : null}
          {packet?.cover_letter ? (
            <CopyRow label="Ön yazı" text={packet.cover_letter} copy={copy} />
          ) : null}
          {answers.map((a, i) => (
            <CopyRow key={i} label={a.question} text={a.answer ?? ''} copy={copy} />
          ))}
          {!packet ? <Txt muted variant="small">Bu ilan için paket yok. Başvuran bilgileri ve kayıtlı cevaplar kullanıldı.</Txt> : null}
        </ScrollView>
      ) : null}
    </View>
  );
}

/** Tek satır durum: spinner + kısa veri. */
function StatusText({ status }: { status: Status }) {
  const { c } = useTheme();
  return (
    <View style={{ flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.sm }} testID="status-line" accessibilityLiveRegion="polite">
      {status.busy ? <ActivityIndicator size="small" color={c.primary} /> : null}
      <Txt weight="600" numberOfLines={1} color={status.tone === 'err' ? 'danger' : undefined} style={{ flex: 1 }}>
        {status.text}
      </Txt>
    </View>
  );
}

function CopyRow({ label, text, copy }: { label: string; text: string; copy: (label: string, text: string) => void }) {
  const { c } = useTheme();
  return (
    <View style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm, gap: space.xs }}>
      <Row>
        <Txt weight="600" variant="small" style={{ flex: 1 }} numberOfLines={2}>
          {label}
        </Txt>
        <Button small kind="ghost" icon="copy-outline" title="Kopyala" onPress={() => copy(label, text)} />
      </Row>
      <Txt variant="small" muted numberOfLines={4} selectable>
        {text}
      </Txt>
    </View>
  );
}

export type { FieldInfo };
