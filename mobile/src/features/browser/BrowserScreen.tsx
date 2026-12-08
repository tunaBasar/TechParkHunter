/**
 * Uygulama içi tarayıcı (Android): ilan başvuru sayfası yerel TphBrowserView'da açılır, doldurma motoru
 * her çerçeveye (iframe dahil) konur, motor formu doldurur; Gönder'e kullanıcı basar. Motor Gönder'e basmaz
 * (tek istisna: kullanıcının onayladığı LinkedIn Easy Apply). Bütün mesajlar Zod ile doğrulanır.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { BackHandler, Keyboard, Pressable, ScrollView, View } from 'react-native';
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
import { ENGINE_SOURCE } from './engine.generated';
import { encodeCmd, parseEngineMsg, type FieldInfo, type FileBlob, type FillCmd, type FillContext } from './protocol';
import { markFillSent, pendingFills, route, totals, type Frames, type RouteAction } from './bridge';
import { eaReduce, type EaState } from './easyApply';
import { browserApi, cvFileName, downloadCv } from './api';

export type BrowserParams = { jobId?: string; url?: string };

type Payload = Omit<FillCmd, 'v' | 'type'>;
type Done = { duplicate: boolean; via: 'in_app' | 'easy_apply'; error?: string };

export const TOP_ONLY_TEXT = 'Bu cihazın WebView sürümü eski: yalnız ana sayfadaki form doldurulur, iframe içindeki formlar doldurulamaz.';

export default function BrowserScreen({ jobId, url }: BrowserParams) {
  if (!tphBrowserAvailable) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: space.xl }}>
        <Empty icon="phone-portrait-outline" title="Uygulama içi tarayıcı bu sürümde yok">
          Uygulamanın güncel Android sürümünü kur.
        </Empty>
      </View>
    );
  }
  // Aynı rota yeni parametrelerle açılırsa (bildirim/derin bağlantı) baştan kurulur.
  return <Browser key={`${jobId ?? ''}|${url ?? ''}`} jobId={jobId} url={url} />;
}

function Browser({ jobId, url }: BrowserParams) {
  const { c } = useTheme();
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const ref = useRef<TphBrowserHandle>(null);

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

  const framesRef = useRef<Frames>({});
  const payloadRef = useRef<Payload | null>(null);
  const eaRef = useRef<EaState>(ea);
  eaRef.current = ea;
  const observedRef = useRef(false);
  const loadingRef = useRef(false);
  const ctxRef = useRef<FillContext | null>(null);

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
      if (p) post(frameId, { v: 1, type: 'fill', ...p });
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
        notes.push(cr.status === 404 ? 'Sunucu bu ilan için doldurma bağlamı vermedi; paket cevapları olmadan doldurulacak.' : 'Başvuru paketi alınamadı; paket cevapları olmadan doldurulacak.');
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
        else notes.push('CV dosyası indirilemedi; dosya alanını kendin seç.');
      }
      payloadRef.current = {
        profile,
        packet: context?.packet ?? null,
        files,
        saved_answers: (context?.saved_answers ?? []).map((s) => ({ question: s.question, value: s.value })),
        options: { easy_apply: !!context?.easy_apply.enabled },
      };
      setPrepNote(notes.length ? notes.join(' ') : null);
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
          setDone(r.ok ? { duplicate: r.data.duplicate, via: 'in_app' } : { duplicate: false, via: 'in_app', error: r.status === 404 ? 'Sunucu başvuruyu kaydetmeyi henüz desteklemiyor; ilan sayfasından "Başvurdum" ile işaretle.' : 'Başvuru gönderildi ama sunucuya kaydedilemedi; ilan sayfasından "Başvurdum" ile işaretle.' });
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
              setDone({ duplicate: false, via: 'easy_apply' });
            }
          }
          return;
        }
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
      if (msg.type === 'fill_result') {
        // Doldurma sırasında odaklanan alan klavyeyi açık bırakmasın.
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
          <Txt muted>Başvuru sayfası hazırlanıyor…</Txt>
        ) : (
          <Empty icon="link-outline" title="Açılacak başvuru adresi yok" action={<Button title="Geri dön" onPress={backToJob} />}>
            Bu ilanın başvuru bağlantısı bulunamadı.
          </Empty>
        )}
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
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
            setBlocked(e.nativeEvent.reason === 'app' ? 'Site uygulama mağazasına yönlendirmek istedi; sayfa tarayıcıda kaldı.' : 'Site bir uygulamaya geçmek istedi; sayfa tarayıcıda kaldı.')
          }
        />
        {ea.k !== 'idle' ? <EaCard ea={ea} onApprove={approve} onCancel={() => eaDispatch({ t: 'cancel' })} /> : null}
      </View>

      <Panel
        open={open}
        setOpen={setOpen}
        totals={t}
        ctx={ctx}
        prepNote={prepNote}
        engineErr={engineErr}
        done={done}
        onBack={backToJob}
        bottom={insets.bottom}
        copy={async (label, text) => {
          await Clipboard.setStringAsync(text);
          toast(`${label} kopyalandı.`);
        }}
      />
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
  const box = { position: 'absolute' as const, left: space.md, right: space.md, bottom: space.md, padding: space.lg, gap: space.sm, borderRadius: radius.md, borderWidth: 1, borderColor: c.border, backgroundColor: c.surface, elevation: 6 };
  if (ea.k === 'ready' || ea.k === 'approving' || ea.k === 'submitting') {
    const s = ea.summary;
    return (
      <View style={box} testID="ea-card">
        <Txt variant="title">Bu haliyle başvuruyorum</Txt>
        <Txt>{[s.company, s.title].filter(Boolean).join(' · ') || 'LinkedIn Easy Apply'}</Txt>
        <Txt muted variant="small">
          {s.steps} adım, {s.fields_filled} alan dolu{s.cv_file ? `, CV: ${s.cv_file}` : ''}. Sayfada bir şey değiştirirsen bu kart geçersiz olur.
        </Txt>
        <Row>
          <Button kind="primary" title={ea.k === 'submitting' ? 'Gönderiliyor…' : 'Onayla'} busy={ea.k !== 'ready'} onPress={onApprove} style={{ flex: 1 }} />
          <Button title="Vazgeç" disabled={ea.k === 'submitting'} onPress={onCancel} style={{ flex: 1 }} />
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
}: {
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
  if (done) {
    return (
      <View style={{ padding: space.md, paddingBottom: space.md + bottom, gap: space.sm, backgroundColor: c.surface, borderTopWidth: 1, borderColor: c.border }}>
        <Notice kind={done.error ? 'warn' : 'ok'}>
          {done.error ?? (done.duplicate ? 'Bu ilan zaten başvuruldu olarak kayıtlı.' : done.via === 'easy_apply' ? 'Easy Apply başvurusu kaydedildi.' : 'Başvurun kaydedildi. İlan "Başvuruldu" oldu.')}
        </Notice>
        <Button kind="primary" icon="arrow-back" title="İlana dön" onPress={onBack} />
      </View>
    );
  }
  const summary = t.frames === 0 ? 'Form aranıyor…' : `${t.filled} alan dolu · ${t.missing} eksik${t.filesOk ? ` · ${t.filesOk} dosya eklendi` : ''}`;
  return (
    <View style={{ backgroundColor: c.surface, borderTopWidth: 1, borderColor: c.border, paddingBottom: bottom, maxHeight: open ? '55%' : undefined }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: space.md, paddingVertical: space.sm, backgroundColor: c.maybeBg }} testID="submit-strip">
        <Ionicons name="hand-left-outline" size={18} color={c.maybe} />
        <Txt variant="small" color="maybe" weight="600" style={{ flex: 1 }}>
          Kontrol et, Gönder'e sen bas. Uygulama göndermez.
        </Txt>
      </View>
      <Pressable accessibilityRole="button" accessibilityLabel="Doldurma paneli" onPress={() => setOpen((o) => !o)} style={{ flexDirection: 'row', alignItems: 'center', padding: space.md, gap: space.sm }}>
        <Txt weight="600" style={{ flex: 1 }}>
          {summary}
        </Txt>
        <Ionicons name={open ? 'chevron-down' : 'chevron-up'} size={20} color={c.muted} />
      </Pressable>
      {open ? (
        <ScrollView contentContainerStyle={{ paddingHorizontal: space.md, paddingBottom: space.md, gap: space.sm }}>
          {prepNote ? <Notice kind="info">{prepNote}</Notice> : null}
          {engineErr ? <Notice kind="err">{engineErr}</Notice> : null}
          {t.filesFailed ? <Notice kind="warn">{`${t.filesFailed} dosya alanına dosya eklenemedi; alanı kendin seç.`}</Notice> : null}
          {t.missingItems.length ? (
            <View style={{ gap: space.xs }}>
              <Txt weight="700">Eksik alanlar</Txt>
              <Txt variant="small" muted>
                Sayfada sarı çerçeveyle işaretli.
              </Txt>
              {t.missingItems.map((m) => (
                <Txt key={`${m.frameId}:${m.key}`} variant="small">
                  • {m.label || m.key}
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
          {!packet ? <Txt muted variant="small">Bu ilan için başvuru paketi yok; yalnız başvuran bilgileri ve kayıtlı cevaplar kullanıldı.</Txt> : null}
        </ScrollView>
      ) : null}
    </View>
  );
}

function CopyRow({ label, text, copy }: { label: string; text: string; copy: (label: string, text: string) => void }) {
  const { c } = useTheme();
  return (
    <View style={{ borderWidth: 1, borderColor: c.border, borderRadius: radius.sm, padding: space.sm, gap: space.xs }}>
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
