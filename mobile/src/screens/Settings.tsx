import { useEffect, useState } from 'react';
import { Platform, View } from 'react-native';
import * as Sharing from 'expo-sharing';
import { File, Paths } from 'expo-file-system';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { apiUrl, authHeaders, requestBlob } from '@/api/client';
import type { Settings as SettingsT } from '@/api/schemas';
import { loadBubblePrefs, setBubbleEnabled, useBubblePrefs } from '@/features/assistant/store';
import { PushStatusRow } from '@/features/push';
import { NotifyCaptureCard, NOTIFY_TEXT } from '@/features/notify';
import { useAuth } from '@/lib/auth';
import { clearCvCache, listCachedCvs, openCachedFile, type CvEntry } from '@/lib/cvCache';
import { errMsg, fmtDateTime, fmtSize, isTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { pickFile, ZIP_TYPES } from '@/lib/pick';
import { space, useTheme, type ThemePref } from '@/theme';
import { Button, Card, Chip, Toggle, ConfirmSheet, ErrorBox, Field, ListRow, Loading, Notice, Row, Screen, SectionTitle, Sheet, Stack, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

type NumKey = 'ai_eval_threshold' | 'outreach_threshold' | 'daily_invite_limit' | 'daily_email_limit' | 'cv_retention_days' | 'phone_cv_cache';
export const NUM: [NumKey, string, string, number, number][] = [
  ['ai_eval_threshold', 'Yapay zeka değerlendirme eşiği', '', 0, 100],
  ['outreach_threshold', 'Outreach eşiği', '', 0, 100],
  ['daily_invite_limit', 'Günlük LinkedIn daveti sınırı', '', 0, 100],
  ['daily_email_limit', 'Günlük mail sınırı', '', 0, 100],
  ['cv_retention_days', 'CV saklama süresi, gün', '', 1, 365],
  ['phone_cv_cache', 'Telefonda tutulacak CV sayısı', '', 1, 50],
];

/** Formu doğrular; hata yoksa PUT gövdesini döner. */
export function buildSettingsPayload(form: Partial<Record<NumKey, string>>): { payload?: Partial<SettingsT>; errors: Record<string, string> } {
  const errors: Record<string, string> = {};
  const payload: Partial<SettingsT> = {};
  for (const [k, label, , min, max] of NUM) {
    if (form[k] === undefined) continue;
    const v = Number(form[k]);
    if (form[k] === '' || !Number.isInteger(v) || v < min || v > max) errors[k] = `${label}: ${min}-${max} arası tam sayı olmalı.`;
    else payload[k] = v;
  }
  return Object.keys(errors).length ? { errors } : { payload, errors };
}

export const MAX_SEARCH_TIMES = 3;

/** Zamanlanmış arama saatleri: SS:DD, tekrarsız, sıralı, en çok 3. */
export function checkSchedule(times: string[]): { times?: string[]; error?: string } {
  const bad = times.find((t) => !isTime(t));
  if (bad) return { error: `Geçersiz saat: ${bad}` };
  const uniq = [...new Set(times)].sort();
  if (uniq.length > MAX_SEARCH_TIMES) return { error: `En çok ${MAX_SEARCH_TIMES} saat seçilebilir.` };
  return { times: uniq };
}

const HOURS = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'));
const MINUTES = ['00', '15', '30', '45'];

function ScheduleCard({ data }: { data: SettingsT }) {
  const qc = useQueryClient();
  const supported = data.search_schedule !== undefined;
  const cur = data.search_schedule ?? { enabled: false, times: [] as string[] };
  const [picking, setPicking] = useState(false);
  const [h, setH] = useState('09');
  const [m, setM] = useState('00');
  const [err, setErr] = useState('');
  const save = useAction((p: Partial<SettingsT>) => api.settings.put(p), { ok: 'Kaydedildi.', onSuccess: (r) => qc.setQueryData(['settings'], r) });
  const put = (enabled: boolean, times: string[]) => {
    const r = checkSchedule(times);
    setErr(r.error ?? '');
    if (r.times) save.mutate({ search_schedule: { enabled, times: r.times } });
  };
  return (
    <Card>
      {!supported ? <Txt variant="small" muted>Sunucu bu ayarı desteklemiyor.</Txt> : null}
      <Toggle label="Otomatik arama" value={cur.enabled} disabled={!supported || save.isPending} onChange={(v) => put(v, cur.times)} />
      <Row style={{ flexWrap: 'wrap' }}>
        {cur.times.map((t) => (
          <Chip key={t} label={`${t}  ✕`} onPress={() => supported && put(cur.enabled, cur.times.filter((x) => x !== t))} />
        ))}
        {supported && cur.times.length < MAX_SEARCH_TIMES ? <Chip label="Saat ekle" onPress={() => setPicking(true)} /> : null}
      </Row>
      {err ? <Notice kind="err">{err}</Notice> : null}
      <Sheet visible={picking} title="Saat seç" onClose={() => setPicking(false)}>
        <Txt variant="small" weight="600">Saat</Txt>
        <Row style={{ flexWrap: 'wrap' }}>
          {HOURS.map((x) => <Chip key={x} label={x} selected={h === x} onPress={() => setH(x)} />)}
        </Row>
        <Txt variant="small" weight="600">Dakika</Txt>
        <Row style={{ flexWrap: 'wrap' }}>
          {MINUTES.map((x) => <Chip key={x} label={x} selected={m === x} onPress={() => setM(x)} />)}
        </Row>
        <Button
          title={`${h}:${m} ekle`}
          kind="primary"
          icon="add"
          onPress={() => {
            setPicking(false);
            put(cur.enabled, [...cur.times, `${h}:${m}`]);
          }}
        />
      </Sheet>
    </Card>
  );
}

export const EASY_APPLY_WARNING =
  'LinkedIn otomasyonu yasaklar, hesabın kısıtlanabilir ya da kapatılabilir. Her başvuruyu sen onaylarsın.';

/** Günlük sınır doğrulaması: 1-25 tam sayı. */
export function parseEasyLimit(v: string): number | null {
  const n = Number(v);
  return v !== '' && Number.isInteger(n) && n >= 1 && n <= 25 ? n : null;
}

function EasyApplyCard({ data }: { data: SettingsT }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [on, setOn] = useState(data.easy_apply_enabled === true);
  const [limit, setLimit] = useState(String(data.easy_apply_daily_limit ?? 10));
  useEffect(() => {
    setOn(data.easy_apply_enabled === true);
    setLimit(String(data.easy_apply_daily_limit ?? 10));
  }, [data.easy_apply_enabled, data.easy_apply_daily_limit]);
  const save = useAction((p: Partial<SettingsT>) => api.settings.put(p), { ok: 'Kaydedildi.', onSuccess: (r) => qc.setQueryData(['settings'], r) });
  const supported = data.easy_apply_enabled !== undefined;
  const n = parseEasyLimit(limit);
  const left = data.easy_apply_remaining_today;
  return (
    <Card>
      <Notice kind="warn" icon="warning-outline">{EASY_APPLY_WARNING}</Notice>
      {!supported ? <Txt variant="small" muted>Sunucu bu ayarı desteklemiyor.</Txt> : null}
      <Toggle label="Easy Apply modu" value={on} disabled={!supported} onChange={(v) => { setOn(v); save.mutate({ easy_apply_enabled: v }, { onError: () => setOn(!v) }); }} />
      <Field label="Günlük sınır" hint="1-25" keyboardType="number-pad" inputMode="numeric" value={limit} onChangeText={(v) => setLimit(v.replace(/[^0-9]/g, ''))} error={n === null ? '1-25 arası tam sayı gir.' : undefined} editable={supported} />
      <Txt variant="small">{left == null ? 'Bugün kalan hak: bilinmiyor' : `Bugün kalan hak: ${left}`}</Txt>
      <Button title="Sınırı kaydet" icon="save-outline" disabled={!supported || n === null || n === data.easy_apply_daily_limit} busy={save.isPending} onPress={() => n !== null && save.mutate({ easy_apply_daily_limit: n })} />
    </Card>
  );
}

export const AUTO_SUBMIT_LABEL = 'Form tamamsa kendisi göndersin';
export const AUTO_SUBMIT_CONFIRM = 'Eksiksiz formlar sen bakmadan gönderilir.';

/** Açarken onay ister, kapatırken istemez. Sunucu ayarı tanımıyorsa (alan yok) anahtar kapalı ve pasif. */
export function AutoSubmitCard({ data }: { data: SettingsT }) {
  const qc = useQueryClient();
  const supported = data.batch_auto_submit !== undefined;
  const [on, setOn] = useState(data.batch_auto_submit === true);
  const [ask, setAsk] = useState(false);
  useEffect(() => setOn(data.batch_auto_submit === true), [data.batch_auto_submit]);
  const save = useAction((p: Partial<SettingsT>) => api.settings.put(p), { ok: 'Kaydedildi.', onSuccess: (r) => qc.setQueryData(['settings'], r) });
  const put = (v: boolean) => {
    setOn(v);
    save.mutate({ batch_auto_submit: v }, { onError: () => setOn(!v) });
  };
  return (
    <Card>
      {!supported ? <Txt variant="small" muted>Sunucu bu ayarı desteklemiyor.</Txt> : null}
      <Toggle label={AUTO_SUBMIT_LABEL} value={on} disabled={!supported || save.isPending} onChange={(v) => (v ? setAsk(true) : put(false))} />
      <ConfirmSheet
        visible={ask}
        title={AUTO_SUBMIT_LABEL}
        text={AUTO_SUBMIT_CONFIRM}
        confirmLabel="Aç"
        onClose={() => setAsk(false)}
        onConfirm={() => {
          setAsk(false);
          put(true);
        }}
      />
    </Card>
  );
}

export const THEME_OPTIONS: [ThemePref, string][] = [['dark', 'Koyu'], ['light', 'Açık'], ['system', 'Sistem']];

/** Asistan balonu aç/kapa, cihazda saklanır. Kapalıyken Ben > Asistan kalır. */
export function BubbleToggle() {
  const prefs = useBubblePrefs();
  useEffect(() => {
    if (!prefs.loaded) void loadBubblePrefs();
  }, [prefs.loaded]);
  return (
    <Row style={{ justifyContent: 'space-between' }}>
      <Txt style={{ flex: 1 }}>Asistan balonu</Txt>
      <Toggle label="Asistan balonu" value={prefs.enabled} onChange={(v) => void setBubbleEnabled(v)} />
    </Row>
  );
}

export function AppearanceRow() {
  const { pref, setPref } = useTheme();
  return (
    <>
      <SectionTitle>Görünüm</SectionTitle>
      <Row>
        {THEME_OPTIONS.map(([k, label]) => <Chip key={k} label={label} selected={pref === k} onPress={() => setPref(k)} />)}
      </Row>
      <BubbleToggle />
    </>
  );
}

function GmailCard() {
  const toast = useToast();
  const secrets = useQuery({ queryKey: ['secrets'], queryFn: api.secrets.list });
  const [addr, setAddr] = useState('');
  const [pwd, setPwd] = useState('');
  const isSet = (n: string) => !!secrets.data?.find((s) => s.name === n)?.set;
  const save = useAction(
    async () => {
      if (addr.trim()) await api.secrets.put('gmail_address', addr.trim());
      if (pwd.trim()) await api.secrets.put('gmail_app_password', pwd.replace(/\s+/g, ''));
    },
    {
      ok: 'Kaydedildi',
      invalidate: [['secrets'], ['inbox']],
      onSuccess: () => {
        setAddr('');
        setPwd('');
      },
    },
  );
  return (
    <Card>
      <Field label={`Gmail adresi${isSet('gmail_address') ? ', kayıtlı' : ''}`} value={addr} onChangeText={setAddr} keyboardType="email-address" autoCapitalize="none" autoComplete="email" placeholder={isSet('gmail_address') ? 'Yeni adres' : 'ornek@gmail.com'} />
      <Field label={`Uygulama şifresi${isSet('gmail_app_password') ? ', kayıtlı' : ''}`} value={pwd} onChangeText={setPwd} secureTextEntry autoCapitalize="none" autoComplete="off" hint="Google Hesabı > Güvenlik > Uygulama şifreleri" />
      <Button title="Kaydet" icon="save-outline" disabled={!addr.trim() && !pwd.trim()} busy={save.isPending} onPress={() => (secrets.isError ? toast(errMsg(secrets.error), 'err') : save.mutate(undefined))} />
    </Card>
  );
}

export default function Settings() {
  const toast = useToast();
  const qc = useQueryClient();
  const { signOut, server } = useAuth();
  const q = useQuery({ queryKey: ['settings'], queryFn: api.settings.get });
  const inbox = useQuery({ queryKey: ['inbox'], queryFn: api.outreach.inbox });
  const refresh = useRefresh(() => Promise.all([q.refetch(), inbox.refetch()]));
  const [form, setForm] = useState<Record<NumKey, string> | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [cached, setCached] = useState<CvEntry[]>([]);
  const [busy, setBusy] = useState('');
  const [askOut, setAskOut] = useState(false);
  const [askClear, setAskClear] = useState(false);

  useEffect(() => {
    if (!q.data) return;
    setForm(Object.fromEntries(NUM.map(([k]) => [k, q.data[k] == null ? '' : String(q.data[k])])) as Record<NumKey, string>);
  }, [q.data]);
  useEffect(() => setCached(listCachedCvs()), []);

  const save = useAction((p: Partial<SettingsT>) => api.settings.put(p), { ok: 'Ayarlar kaydedildi.', onSuccess: (r) => qc.setQueryData(['settings'], r) });
  const check = useAction(() => api.outreach.checkInbox(), { ok: 'Gelen kutusu kontrol edildi.', invalidate: [['inbox']] });

  function submit() {
    if (!form) return;
    const { payload, errors: e } = buildSettingsPayload(form);
    setErrors(e);
    if (payload) save.mutate(payload);
  }
  async function exportAll() {
    setBusy('exp');
    const name = `techpark-hunter-yedek-${new Date().toISOString().slice(0, 10)}.zip`;
    try {
      if (Platform.OS === 'web') {
        const blob = await requestBlob('/export');
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = name;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
      } else {
        const f = await File.downloadFileAsync(apiUrl('/export'), new File(Paths.cache, name), { headers: authHeaders(), idempotent: true });
        await Sharing.shareAsync(f.uri, { mimeType: 'application/zip', dialogTitle: name });
      }
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setBusy('');
    }
  }
  async function importZip() {
    try {
      const f = await pickFile(ZIP_TYPES);
      if (!f) return;
      setBusy('imp');
      await api.importZip(f);
      toast('İçe aktarıldı');
      await qc.invalidateQueries();
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setBusy('');
    }
  }

  const ib = inbox.data;
  return (
    <Screen refresh={refresh}>
      <AppearanceRow />
      {q.isLoading || !form ? (
        q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : <Loading rows={3} />
      ) : (
        <>
          <SectionTitle>Eşikler ve limitler</SectionTitle>
          <Card>
            <Stack>
              {NUM.map(([k, label, hint]) => (
                <Field key={k} label={label} hint={hint || undefined} error={errors[k]} keyboardType="number-pad" inputMode="numeric" value={form[k]} onChangeText={(v) => setForm({ ...form, [k]: v.replace(/[^0-9]/g, '') })} />
              ))}
            </Stack>
          </Card>
          <Button title="Ayarları kaydet" kind="primary" icon="save-outline" busy={save.isPending} onPress={submit} />
        </>
      )}

      {q.data ? (
        <>
          <SectionTitle>Otomatik arama</SectionTitle>
          <ScheduleCard data={q.data} />
        </>
      ) : null}

      {q.data ? (
        <>
          <SectionTitle>LinkedIn Easy Apply</SectionTitle>
          <EasyApplyCard data={q.data} />
        </>
      ) : null}

      {q.data ? (
        <>
          <SectionTitle>Başvuru</SectionTitle>
          <AutoSubmitCard data={q.data} />
        </>
      ) : null}

      <SectionTitle>Bildirimler</SectionTitle>
      <Card style={{ paddingVertical: 0 }}>
        <PushStatusRow />
      </Card>

      <SectionTitle>{NOTIFY_TEXT.title}</SectionTitle>
      <NotifyCaptureCard />

      <SectionTitle>Gmail</SectionTitle>
      <GmailCard />

      <SectionTitle>Gelen kutusu takibi</SectionTitle>
      <Card>
        {inbox.isError ? <ErrorBox error={inbox.error} onRetry={() => inbox.refetch()} /> : null}
        {ib && !ib.configured ? <Notice kind="warn">Gmail bağlı değil</Notice> : null}
        {ib && ib.configured ? (
          <Txt variant="small" muted>
            {`${ib.checked_at ? `Son kontrol: ${fmtDateTime(ib.checked_at)}. ` : ''}${
              ib.ok === false ? ib.error || 'Son kontrol başarısız.' : ib.ok ? `Cevap ${ib.replies ?? 0}, geri dönen ${ib.bounces ?? 0}, otomatik yanıt ${ib.auto_replies ?? 0}.` : ''
            }`}
          </Txt>
        ) : null}
        <Button title="Şimdi kontrol et" icon="mail-unread-outline" busy={check.isPending} disabled={ib ? !ib.configured : false} onPress={() => check.mutate(undefined)} />
      </Card>

      <SectionTitle>Telefondaki CV önbelleği</SectionTitle>
      <Card style={cached.length ? { paddingVertical: 0 } : undefined}>
        {cached.length === 0 ? (
          <Txt variant="small" muted>{Platform.OS === 'web' ? 'Yalnız telefonda' : 'Önbellekte CV yok'}</Txt>
        ) : (
          cached.map((c) => (
            <ListRow key={c.id} icon="document-outline" title={c.name} subtitle={`${fmtSize(c.size)}, ${fmtDateTime(c.ts)}`} onPress={() => openCachedFile(c.id, c.name).catch((e) => toast(errMsg(e), 'err'))} />
          ))
        )}
      </Card>
      {cached.length ? <Button title="Önbelleği temizle" kind="danger" icon="trash-outline" onPress={() => setAskClear(true)} /> : null}

      <SectionTitle>Yedek</SectionTitle>
      <Card>
        <Txt variant="small" muted>Şifre ve API anahtarları hariç</Txt>
        <Button title="Dışa aktar (.zip)" icon="download-outline" busy={busy === 'exp'} onPress={exportAll} />
        <Button title="İçe aktar (.zip)" icon="cloud-upload-outline" busy={busy === 'imp'} onPress={importZip} />
      </Card>

      <SectionTitle>Hesap</SectionTitle>
      <Card>
        <Txt variant="small" muted selectable>{`Sunucu: ${server}`}</Txt>
        <Button title="Çıkış yap" kind="danger" icon="log-out-outline" onPress={() => setAskOut(true)} />
      </Card>
      <Txt variant="tiny" muted style={{ textAlign: 'center', marginTop: space.md }}>TechPark Hunter</Txt>

      <ConfirmSheet visible={askOut} danger title="Çıkış yapılsın mı?" text="Bu cihazda bildirim gelmez." confirmLabel="Çıkış yap" onClose={() => setAskOut(false)} onConfirm={() => { setAskOut(false); void signOut({ remote: true }); }} />
      <ConfirmSheet visible={askClear} danger title="Önbellek temizlensin mi?" text="Sunucudaki kopyalar kalır." confirmLabel="Temizle" onClose={() => setAskClear(false)} onConfirm={() => { clearCvCache(); setCached([]); setAskClear(false); toast('Temizlendi'); }} />
    </Screen>
  );
}
