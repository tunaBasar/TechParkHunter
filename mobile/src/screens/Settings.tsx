import { useEffect, useState } from 'react';
import { Platform, View } from 'react-native';
import * as Sharing from 'expo-sharing';
import { File, Paths } from 'expo-file-system';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { apiUrl, authHeaders, requestBlob } from '@/api/client';
import type { Settings as SettingsT } from '@/api/schemas';
import { PushStatusRow } from '@/features/push';
import { useAuth } from '@/lib/auth';
import { clearCvCache, listCachedCvs, openCachedFile, type CvEntry } from '@/lib/cvCache';
import { errMsg, fmtDateTime, fmtSize, isTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { pickFile, ZIP_TYPES } from '@/lib/pick';
import { space } from '@/theme';
import { Button, Card, Chip, Toggle, ConfirmSheet, ErrorBox, Field, ListRow, Loading, Notice, Row, Screen, SectionTitle, Stack, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

type NumKey = 'auto_packet_daily_limit' | 'ai_eval_threshold' | 'outreach_threshold' | 'daily_invite_limit' | 'daily_email_limit' | 'cv_retention_days' | 'phone_cv_cache';
export const NUM: [NumKey, string, string, number, number][] = [
  ['auto_packet_daily_limit', 'Günde en çok kaç ilana CV hazırlansın', 'Yapay zeka uygun bulduğu ilanlar için CV ve ön yazıyı kendiliğinden hazırlar. 0 kapatır.', 0, 20],
  ['ai_eval_threshold', 'Yapay zeka değerlendirme eşiği', 'Bu ATS puanının üstündeki ilanlar yapay zekaya gider.', 0, 100],
  ['outreach_threshold', 'Outreach eşiği', 'Yapay zeka puanı bunun üstündeki ilanlar için İK mail ve davet taslağı hazırlanır.', 0, 100],
  ['daily_invite_limit', 'Günlük LinkedIn daveti sınırı', '', 0, 100],
  ['daily_email_limit', 'Günlük mail sınırı', '', 0, 100],
  ['cv_retention_days', 'CV saklama süresi, gün', 'Gönderilmemiş paketlerin CV’leri bu süreden sonra silinir.', 1, 365],
  ['phone_cv_cache', 'Telefonda tutulacak CV sayısı', 'Son açılan PDF’ler cihazda saklanır, yenisi gelince en eskisi silinir.', 1, 50],
];

/** Eski sunucuda olmayabilen alanlar: yoksa formda gösterilmez, gövdeye girmez. */
const OPTIONAL = new Set<NumKey>(['auto_packet_daily_limit']);

/** Formu doğrular; hata yoksa PUT gövdesini döner. */
export function buildSettingsPayload(form: Partial<Record<NumKey, string>>, times: string[]): { payload?: Partial<SettingsT>; errors: Record<string, string> } {
  const errors: Record<string, string> = {};
  const payload: Partial<SettingsT> = {};
  for (const [k, label, , min, max] of NUM) {
    if (form[k] === undefined || (form[k] === '' && OPTIONAL.has(k))) continue;
    const v = Number(form[k]);
    if (form[k] === '' || !Number.isInteger(v) || v < min || v > max) errors[k] = `${label}: ${min}-${max} arası tam sayı olmalı.`;
    else payload[k] = v;
  }
  const bad = times.find((t) => !isTime(t));
  if (bad) errors.collect_times = `Geçersiz saat: ${bad} (SS:DD)`;
  else payload.collect_times = [...new Set(times)].sort();
  return Object.keys(errors).length ? { errors } : { payload, errors };
}

export const EASY_APPLY_WARNING =
  'LinkedIn sözleşmesi otomasyonu yasaklar. Easy Apply modunu açarsan hesabın kısıtlanabilir ya da kapatılabilir. Risk sende. Her başvuruyu önce sen onaylarsın.';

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
      {!supported ? <Txt variant="small" muted>Sunucu bu ayarı henüz sunmuyor.</Txt> : null}
      <Toggle label="Easy Apply modu" value={on} disabled={!supported} onChange={(v) => { setOn(v); save.mutate({ easy_apply_enabled: v }, { onError: () => setOn(!v) }); }} />
      <Field label="Günlük sınır" hint="1-25 arası." keyboardType="number-pad" inputMode="numeric" value={limit} onChangeText={(v) => setLimit(v.replace(/[^0-9]/g, ''))} error={n === null ? '1-25 arası tam sayı gir.' : undefined} editable={supported} />
      <Txt variant="small">{left == null ? 'Bugün kalan hak: bilinmiyor' : `Bugün kalan hak: ${left}`}</Txt>
      <Button title="Sınırı kaydet" icon="save-outline" disabled={!supported || n === null || n === data.easy_apply_daily_limit} busy={save.isPending} onPress={() => n !== null && save.mutate({ easy_apply_daily_limit: n })} />
    </Card>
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
      ok: 'Gmail bilgileri kaydedildi.',
      invalidate: [['secrets'], ['inbox']],
      onSuccess: () => {
        setAddr('');
        setPwd('');
      },
    },
  );
  return (
    <Card>
      <Txt variant="small" muted>Mail gönderimi ve gelen kutusu takibi için. Uygulama şifresi şifreli saklanır, bir daha gösterilmez.</Txt>
      <Field label={`Gmail adresi${isSet('gmail_address') ? ', kayıtlı' : ''}`} value={addr} onChangeText={setAddr} keyboardType="email-address" autoCapitalize="none" autoComplete="email" placeholder={isSet('gmail_address') ? 'Değiştirmek için yeni adres yaz' : 'ornek@gmail.com'} />
      <Field label={`Uygulama şifresi${isSet('gmail_app_password') ? ', kayıtlı' : ''}`} value={pwd} onChangeText={setPwd} secureTextEntry autoCapitalize="none" autoComplete="off" hint="Google Hesabı > Güvenlik > Uygulama şifreleri. 16 karakterdir." />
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
  const [times, setTimes] = useState<string[]>([]);
  const [newTime, setNewTime] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [cached, setCached] = useState<CvEntry[]>([]);
  const [busy, setBusy] = useState('');
  const [askOut, setAskOut] = useState(false);
  const [askClear, setAskClear] = useState(false);

  useEffect(() => {
    if (!q.data) return;
    setForm(Object.fromEntries(NUM.map(([k]) => [k, q.data[k] == null ? '' : String(q.data[k])])) as Record<NumKey, string>);
    setTimes(q.data.collect_times);
  }, [q.data]);
  useEffect(() => setCached(listCachedCvs()), []);

  const save = useAction((p: Partial<SettingsT>) => api.settings.put(p), { ok: 'Ayarlar kaydedildi.', onSuccess: (r) => qc.setQueryData(['settings'], r) });
  const check = useAction(() => api.outreach.checkInbox(), { ok: 'Gelen kutusu kontrol edildi.', invalidate: [['inbox']] });

  function submit() {
    if (!form) return;
    const { payload, errors: e } = buildSettingsPayload(form, times);
    setErrors(e);
    if (payload) save.mutate(payload);
  }
  function addTime() {
    const t = newTime.trim();
    if (!isTime(t)) return setErrors((e) => ({ ...e, collect_times: 'Saat SS:DD biçiminde olmalı (ör. 08:30).' }));
    setTimes((l) => [...new Set([...l, t])].sort());
    setNewTime('');
    setErrors(({ collect_times: _, ...rest }) => rest);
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
      toast('İçe aktarma tamamlandı.');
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
      {q.isLoading || !form ? (
        q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : <Loading rows={3} />
      ) : (
        <>
          <SectionTitle>Eşikler ve limitler</SectionTitle>
          <Card>
            <Stack>
              {NUM.filter(([k]) => !OPTIONAL.has(k) || q.data?.[k] != null).map(([k, label, hint]) => (
                <Field key={k} label={label} hint={hint || undefined} error={errors[k]} keyboardType="number-pad" inputMode="numeric" value={form[k]} onChangeText={(v) => setForm({ ...form, [k]: v.replace(/[^0-9]/g, '') })} />
              ))}
            </Stack>
          </Card>
          <SectionTitle>Toplama saatleri</SectionTitle>
          <Card>
            <Txt variant="small" muted>İlanlar her gün bu saatlerde toplanır, saatler sunucu saatidir. Boş bırakırsan otomatik toplama kapanır.</Txt>
            <Row style={{ flexWrap: 'wrap' }}>
              {times.length ? times.map((t) => <Chip key={t} label={`${t}  ✕`} onPress={() => setTimes((l) => l.filter((x) => x !== t))} />) : <Txt variant="small" muted>Otomatik toplama kapalı.</Txt>}
            </Row>
            <Row style={{ alignItems: 'flex-end' }}>
              <View style={{ flex: 1 }}>
                <Field label="Yeni saat" value={newTime} onChangeText={setNewTime} placeholder="08:30" keyboardType="numbers-and-punctuation" maxLength={5} error={errors.collect_times} onSubmitEditing={addTime} />
              </View>
              <Button title="Ekle" icon="add" onPress={addTime} />
            </Row>
          </Card>
          <Button title="Ayarları kaydet" kind="primary" icon="save-outline" busy={save.isPending} onPress={submit} />
        </>
      )}

      {q.data ? (
        <>
          <SectionTitle>LinkedIn Easy Apply</SectionTitle>
          <EasyApplyCard data={q.data} />
        </>
      ) : null}

      <SectionTitle>Bildirimler</SectionTitle>
      <Card style={{ paddingVertical: 0 }}>
        <PushStatusRow />
      </Card>

      <SectionTitle>Gmail</SectionTitle>
      <GmailCard />

      <SectionTitle>Gelen kutusu takibi</SectionTitle>
      <Card>
        {inbox.isError ? <ErrorBox error={inbox.error} onRetry={() => inbox.refetch()} /> : null}
        {ib && !ib.configured ? <Notice kind="warn">Gmail adresi ve uygulama şifresi tanımlı değil. Yukarıdan ekle.</Notice> : null}
        {ib && ib.configured ? (
          <Txt variant="small" muted>
            {`${ib.checked_at ? `Son kontrol: ${fmtDateTime(ib.checked_at)}. ` : 'Henüz kontrol edilmedi. '}${
              ib.ok === false ? ib.error || 'Son kontrol başarısız.' : ib.ok ? `Cevap ${ib.replies ?? 0}, geri dönen ${ib.bounces ?? 0}, otomatik yanıt ${ib.auto_replies ?? 0}.` : ''
            }`}
          </Txt>
        ) : null}
        <Txt variant="tiny" muted>Gönderdiğin adreslerden gelen cevaplar, geri dönen mailler ve otomatik yanıtlar 15 dakikada bir ayrıştırılır; cevapta bildirim gelir.</Txt>
        <Button title="Şimdi kontrol et" icon="mail-unread-outline" busy={check.isPending} disabled={ib ? !ib.configured : false} onPress={() => check.mutate(undefined)} />
      </Card>

      <SectionTitle>Telefondaki CV önbelleği</SectionTitle>
      <Card style={cached.length ? { paddingVertical: 0 } : undefined}>
        {cached.length === 0 ? (
          <Txt variant="small" muted>{Platform.OS === 'web' ? 'Önbellek yalnızca telefonda tutulur.' : 'Önbellekte CV yok. Açtığın CV’ler çevrimdışı da açılabilsin diye burada tutulur.'}</Txt>
        ) : (
          cached.map((c) => (
            <ListRow key={c.id} icon="document-outline" title={c.name} subtitle={`${fmtSize(c.size)}, ${fmtDateTime(c.ts)}`} onPress={() => openCachedFile(c.id, c.name).catch((e) => toast(errMsg(e), 'err'))} />
          ))
        )}
      </Card>
      {cached.length ? <Button title="Önbelleği temizle" kind="danger" icon="trash-outline" onPress={() => setAskClear(true)} /> : null}

      <SectionTitle>Yedek</SectionTitle>
      <Card>
        <Txt variant="small" muted>Hayat Belgesi, Arama Profili, ayarlar ve başvuru geçmişi. Şifre ve API anahtarları dosyaya girmez.</Txt>
        <Button title="Dışa aktar (.zip)" icon="download-outline" busy={busy === 'exp'} onPress={exportAll} />
        <Button title="İçe aktar (.zip)" icon="cloud-upload-outline" busy={busy === 'imp'} onPress={importZip} />
      </Card>

      <SectionTitle>Hesap</SectionTitle>
      <Card>
        <Txt variant="small" muted selectable>{`Sunucu: ${server}`}</Txt>
        <Button title="Çıkış yap" kind="danger" icon="log-out-outline" onPress={() => setAskOut(true)} />
      </Card>
      <Txt variant="tiny" muted style={{ textAlign: 'center', marginTop: space.md }}>TechPark Hunter</Txt>

      <ConfirmSheet visible={askOut} danger title="Çıkış yapılsın mı?" text="Bu cihazın oturumu kapanır, bildirim kaydı silinir." confirmLabel="Çıkış yap" onClose={() => setAskOut(false)} onConfirm={() => { setAskOut(false); void signOut({ remote: true }); }} />
      <ConfirmSheet visible={askClear} danger title="Önbellek temizlensin mi?" text="Telefonda saklanan tüm CV PDF’leri silinir. Sunucudaki kopyalar etkilenmez." confirmLabel="Temizle" onClose={() => setAskClear(false)} onConfirm={() => { clearCvCache(); setCached([]); setAskClear(false); toast('Önbellek temizlendi.'); }} />
    </Screen>
  );
}
