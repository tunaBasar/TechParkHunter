import { useEffect, useState } from 'react';
import { Linking, View } from 'react-native';
import { useRouter, type Href } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { CampaignCompany, CampaignJob, Park, ParkPreview, PrepareResult, Settings } from '@/api/schemas';
import { useAiName } from '@/lib/ai';
import { fmtDateTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space, useTheme } from '@/theme';
import { BottomBar, Button, Checkbox, Chip, Empty, ErrorBox, Field, Loading, Notice, Pill, Row, Screen, SectionTitle, Sheet, Stack, Toggle, Txt } from '@/ui';

export const QUEUE_HREF = '/kuyruk?kampanya=1' as Href;
const RUNNING = new Set(['queued', 'pending', 'running']);
export const isRunning = (j: CampaignJob | null | undefined) => !!j && RUNNING.has(j.state);

const SKIP_LABELS: Record<string, string> = {
  no_email: 'geçerli adres yok',
  invalid_email: 'geçerli adres yok',
  already_emailed: 'daha önce yazıldı',
  emailed: 'daha önce yazıldı',
  applied: 'aynı firmaya başvuruldu',
  already_applied: 'aynı firmaya başvuruldu',
  suspicious: 'şüpheli adres',
  suspicious_email: 'şüpheli adres',
  city: 'şehir dışı',
  out_of_city: 'şehir dışı',
  sector: 'ilgisiz sektör',
  irrelevant_sector: 'ilgisiz sektör',
  irrelevant: 'ilgisiz sektör',
  bounced: 'geri dönmüş adres',
  unverified_site: 'doğrulanmamış site',
};
const skipLabel = (k: string) => SKIP_LABELS[k] ?? k.replace(/_/g, ' ');

/** "38 hazır · 12 daha önce yazıldı · 5 şehir dışı" */
export function prepareLine(r: Pick<PrepareResult, 'prepared' | 'skipped'>): string {
  const parts = [`${r.prepared} hazır`];
  for (const [k, n] of Object.entries(r.skipped)) if (n > 0) parts.push(`${n} ${skipLabel(k)}`);
  return parts.join(' · ');
}

export const jobLine = (j: CampaignJob, parks: Park[]) => {
  const name = parks.find((p) => p.slug === j.slug)?.name || j.slug;
  return j.total > 0 ? `${name} · ${j.done}/${j.total}` : name;
};

export const isBulk = (j: CampaignJob | null | undefined) => !!j && j.kind !== 'draft' && j.kind !== 'verify' && ((j.parks_total ?? 0) > 1 || (j.results?.length ?? 0) > 1);

/** "2/5 · Teknopark İzmir · 34/96" */
export function bulkLine(j: CampaignJob): string {
  const name = j.current_park?.name || j.current_park?.slug || '';
  const parts = [`${Math.min(j.parks_total, j.parks_done + 1)}/${j.parks_total}`];
  if (name) parts.push(name);
  if (j.total > 0) parts.push(`${j.done}/${j.total}`);
  return parts.join(' · ');
}

/** "5 park tarandı · 120 yeni firma · 38 e-postalı" */
export function bulkSummary(j: CampaignJob): string {
  const ok = (j.results ?? []).filter((r) => !r.error);
  const sum = (k: 'new' | 'with_email') => ok.reduce((n, r) => n + r[k], 0);
  return `${ok.length} park tarandı · ${sum('new')} yeni firma · ${sum('with_email')} e-postalı`;
}

/** Bitmiş taslak işi: "12 hazır · 26 kaldı" ya da "38 hazır · 12 daha önce yazıldı". */
export function draftDoneLine(j: CampaignJob, skipped: Record<string, number>): string {
  const prepared = j.result?.prepared ?? j.done;
  if (j.state === 'limited') return `${prepared} hazır · ${j.result?.remaining ?? Math.max(0, j.total - j.done)} kaldı`;
  return prepareLine({ prepared, skipped });
}

/** Seçili parklarda yazılabilecek firma tahmini. */
export const candidateEstimate = (parks: Park[], sel: Set<string>) =>
  parks.filter((p) => sel.has(p.slug)).reduce((n, p) => n + Math.max(0, p.with_email - p.emailed - p.bounced), 0);

export function TemplateConsentSheet({ consent, busy, onAccept, onClose }: { consent: PrepareResult | null; busy: boolean; onAccept: () => void; onClose: () => void }) {
  return (
    <Sheet visible={!!consent} title="Şablonla hazırla" onClose={onClose}>
      {consent?.reason ? <Txt variant="small" muted>{consent.reason}</Txt> : null}
      {consent?.template ? (
        <Stack gap={space.xs}>
          <Txt weight="600" selectable>{consent.template.subject}</Txt>
          <Txt variant="small" selectable>{consent.template.body}</Txt>
        </Stack>
      ) : null}
      <Button title="Şablonla hazırla" kind="primary" icon="document-text-outline" busy={busy} onPress={onAccept} />
      <Button title="Vazgeç" kind="ghost" onPress={onClose} />
    </Sheet>
  );
}

export const is404 = (e: unknown) => e instanceof ApiError && e.status === 404;

function Bar({ value, max }: { value: number; max: number }) {
  const { c } = useTheme();
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  return (
    <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max, now: value }} style={{ height: 4, borderRadius: 2, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
    </View>
  );
}

function ParkRow({ p, selected, onToggle, job, parks, busy, onScan, onCancel, canceling }: {
  p: Park; selected: boolean; onToggle: () => void; job: CampaignJob | null | undefined; parks: Park[]; busy: boolean; onScan: () => void; onCancel: () => void; canceling: boolean;
}) {
  const { c } = useTheme();
  const mine = isRunning(job) && job!.kind !== 'draft' && job!.kind !== 'verify' && !isBulk(job) && job!.slug === p.slug;
  const stats = [`${p.firms} firma`, `${p.with_email} e-postalı`, `${p.emailed} yazıldı`, `${p.replied} cevap`, `${p.bounced} geri döndü`].join(' · ');
  return (
    <View style={{ paddingVertical: space.md, gap: space.sm, borderBottomWidth: 0.5, borderColor: c.border }}>
      <Row style={{ alignItems: 'flex-start' }}>
        <Checkbox checked={selected} onChange={onToggle} label={`${p.name} seç`} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt variant="title" numberOfLines={1}>{p.name || p.slug}</Txt>
          <Txt variant="small" muted>{p.city}</Txt>
          <Txt variant="small" tabular>{stats}</Txt>
          {p.unverified > 0 ? <Pill label={`${p.unverified} doğrulanmamış`} tone="maybe" /> : null}
          <Txt variant="tiny" muted>{p.last_scan_at ? `Son tarama: ${fmtDateTime(p.last_scan_at)}` : 'Taranmadı'}</Txt>
        </View>
        {mine ? null : <Button small title="Tara" icon="search-outline" disabled={busy} onPress={onScan} accessibilityLabel={`${p.name} tara`} />}
      </Row>
      {mine && job ? (
        <Stack gap={space.xs}>
          <Row>
            <Txt variant="small" weight="600" style={{ flex: 1 }}>{jobLine(job, parks)}</Txt>
            <Button small title="Durdur" icon="stop" busy={canceling} onPress={onCancel} />
          </Row>
          <Bar value={job.done} max={job.total} />
          {job.detail ? <Txt variant="tiny" muted numberOfLines={1}>{job.detail}</Txt> : null}
        </Stack>
      ) : null}
    </View>
  );
}

export const confidenceLabel = (v: number | null) => (v == null ? '' : `%${Math.round(v * 100)} güven`);

function CompanyRow({ co, onDone }: { co: CampaignCompany; onDone: () => void }) {
  const { c } = useTheme();
  const [edit, setEdit] = useState(false);
  const [site, setSite] = useState(co.website);
  const [mail, setMail] = useState(co.contact_email);
  const inv = [['campaign']];
  const confirm = useAction(() => api.campaign.confirmSite(co.id), { ok: 'Site onaylandı.', invalidate: inv, onSuccess: onDone });
  const save = useAction(() => api.campaign.setSite(co.id, { website: site.trim(), contact_email: mail.trim() }), {
    ok: 'Kaydedildi',
    invalidate: inv,
    onSuccess: () => {
      setEdit(false);
      onDone();
    },
  });
  const conf = confidenceLabel(co.website_confidence);
  return (
    <View style={{ paddingVertical: space.md, gap: space.xs, borderBottomWidth: 0.5, borderColor: c.border }}>
      <Txt variant="title" numberOfLines={1}>{co.name}</Txt>
      <Txt variant="small" muted>{[co.park_name, conf].filter(Boolean).join(' · ')}</Txt>
      {co.website ? (
        <Button small kind="ghost" icon="open-outline" title={co.website} onPress={() => Linking.openURL(co.website)} accessibilityLabel={`${co.name} sitesini aç`} />
      ) : (
        <Txt variant="small" muted>Site yok</Txt>
      )}
      {co.website_reasons.map((w) => (
        <Txt key={w} variant="tiny" muted>{`• ${w}`}</Txt>
      ))}
      {co.contact_email ? <Txt variant="small" selectable>{co.contact_email}</Txt> : null}
      {co.email_warning ? <Notice kind="warn">{co.email_warning}</Notice> : null}
      {edit ? (
        <Stack gap={space.sm}>
          <Field label="Site" value={site} onChangeText={setSite} keyboardType="url" autoCapitalize="none" autoCorrect={false} placeholder="https://" />
          <Field label="E-posta" value={mail} onChangeText={setMail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} hint="Boş bırakırsan mevcut adres silinir" />
          <Row>
            <Button small kind="primary" title="Kaydet" icon="save-outline" disabled={!site.trim()} busy={save.isPending} accessibilityLabel={`${co.name} sitesini kaydet`} onPress={() => save.mutate(undefined)} />
            <Button small kind="ghost" title="Vazgeç" onPress={() => setEdit(false)} />
          </Row>
        </Stack>
      ) : (
        <Row>
          <Button small title="Siteyi onayla" icon="checkmark" disabled={!co.website} busy={confirm.isPending} onPress={() => confirm.mutate(undefined)} accessibilityLabel={`${co.name} sitesini onayla`} />
          <Button small kind="ghost" title="Elle gir" icon="create-outline" onPress={() => setEdit(true)} accessibilityLabel={`${co.name} için elle gir`} />
        </Row>
      )}
    </View>
  );
}

export function UnverifiedSites({ slugs, running, busy, onVerify, onChanged }: { slugs: string[]; running: boolean; busy: boolean; onVerify: () => void; onChanged: () => void }) {
  const q = useQuery({ queryKey: ['campaign', 'companies', slugs.join(',')], queryFn: () => api.campaign.companies(slugs, 'unverified'), retry: false });
  const list = q.data?.companies ?? [];
  return (
    <Stack gap={space.sm}>
      <SectionTitle>Doğrulanmamış siteler</SectionTitle>
      <Txt variant="small" muted>Tahmin edilen siteler firma adı, adres ve içerikle denetlenir. Doğrulanmamış sitelerin adresleri kampanyaya girmez.</Txt>
      <Button title="Siteleri yeniden doğrula" icon="shield-checkmark-outline" disabled={running} busy={busy} onPress={onVerify} />
      {q.isLoading ? <Loading rows={1} /> : q.isError ? (is404(q.error) ? null : <ErrorBox error={q.error} onRetry={() => q.refetch()} />) : list.length === 0 ? (
        <Txt variant="small" muted>Doğrulanmamış site yok.</Txt>
      ) : (
        <View>
          {list.map((co) => (
            <CompanyRow key={String(co.id)} co={co} onDone={onChanged} />
          ))}
        </View>
      )}
    </Stack>
  );
}

export function AddParkSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const empty = { name: '', city: '', list_url: '', detail_pattern: '' };
  const [f, setF] = useState(empty);
  const [prev, setPrev] = useState<ParkPreview | null>(null);
  const input = () => ({ name: f.name.trim(), city: f.city.trim(), list_url: f.list_url.trim(), ...(f.detail_pattern.trim() ? { detail_pattern: f.detail_pattern.trim() } : {}) });
  const ready = !!(f.name.trim() && f.city.trim() && /^https?:\/\/\S+/.test(f.list_url.trim()));
  const set = (k: keyof typeof empty) => (v: string) => {
    setF({ ...f, [k]: v });
    setPrev(null);
  };
  const preview = useAction(() => api.campaign.preview(input()), { onSuccess: (r) => setPrev(r) });
  const close = () => {
    setF(empty);
    setPrev(null);
    onClose();
  };
  const save = useAction(() => api.campaign.addPark(input()), { ok: 'Kaydedildi', invalidate: [['campaign', 'parks']], onSuccess: close });
  return (
    <Sheet visible={visible} title="Teknokent ekle" onClose={close}>
      <Field label="Ad" value={f.name} onChangeText={set('name')} />
      <Field label="Şehir" value={f.city} onChangeText={set('city')} />
      <Field label="Liste adresi" value={f.list_url} onChangeText={set('list_url')} keyboardType="url" autoCapitalize="none" autoCorrect={false} placeholder="https://" />
      <Field label="Detay kalıbı" value={f.detail_pattern} onChangeText={set('detail_pattern')} autoCapitalize="none" autoCorrect={false} hint="İsteğe bağlı" />
      <Button title="Önizle" icon="eye-outline" disabled={!ready} busy={preview.isPending} onPress={() => preview.mutate(undefined)} />
      {prev ? (
        <Stack gap={space.xs}>
          <Txt weight="600">{`${prev.found} firma bulundu`}</Txt>
          {prev.sample.map((x) => (typeof x === 'string' ? x : x.name)).filter(Boolean).slice(0, 5).map((n, i) => (
            <Txt key={`${i}-${n}`} variant="small" muted numberOfLines={1}>{n}</Txt>
          ))}
        </Stack>
      ) : null}
      <Button title="Kaydet" kind="primary" icon="save-outline" disabled={!prev || prev.found === 0} busy={save.isPending} onPress={() => save.mutate(undefined)} />
    </Sheet>
  );
}

function TagInput({ label, values, onChange }: { label: string; values: string[]; onChange: (v: string[]) => void }) {
  const [t, setT] = useState('');
  const add = () => {
    const parts = t.split(',').map((x) => x.trim()).filter((x) => x && !values.includes(x));
    if (parts.length) onChange([...values, ...parts]);
    setT('');
  };
  return (
    <Stack gap={space.sm}>
      <Row>
        <View style={{ flex: 1 }}>
          <Field label={label} value={t} onChangeText={setT} onSubmitEditing={add} returnKeyType="done" />
        </View>
        <Button small title="Ekle" icon="add" disabled={!t.trim()} onPress={add} accessibilityLabel={`${label} ekle`} />
      </Row>
      {values.length ? (
        <Row style={{ flexWrap: 'wrap' }}>
          {values.map((v) => (
            <Chip key={v} label={v} icon="close" selected onPress={() => onChange(values.filter((x) => x !== v))} />
          ))}
        </Row>
      ) : null}
    </Stack>
  );
}

type CS = NonNullable<Settings['campaign_settings']>;
export function CampaignSettingsCard({ data }: { data: Settings }) {
  const qc = useQueryClient();
  const cur = data.campaign_settings;
  const [cs, setCs] = useState<CS | undefined>(cur);
  useEffect(() => setCs(cur), [cur]);
  const save = useAction((v: CS) => api.settings.put({ campaign_settings: { cities_office: v.cities_office, allow_remote: v.allow_remote, sector_filter: v.sector_filter, extra_keywords: v.extra_keywords } }), {
    ok: 'Kaydedildi',
    onSuccess: (r) => qc.setQueryData(['settings'], r),
  });
  if (!cs) return <Txt variant="small" muted>Sunucu bu ayarı desteklemiyor.</Txt>;
  return (
    <Stack>
      <TagInput label="Ofis şehirleri" values={cs.cities_office} onChange={(cities_office) => setCs({ ...cs, cities_office })} />
      <Row>
        <Toggle value={cs.allow_remote} onChange={(allow_remote) => setCs({ ...cs, allow_remote })} label="Uzaktan da olur" />
        <Txt variant="small" style={{ flex: 1 }}>Uzaktan da olur</Txt>
      </Row>
      <Row>
        <Toggle value={cs.sector_filter} onChange={(sector_filter) => setCs({ ...cs, sector_filter })} label="Sektör süzgeci" />
        <Txt variant="small" style={{ flex: 1 }}>Sektör süzgeci</Txt>
      </Row>
      <TagInput label="Ek anahtar kelimeler" values={cs.extra_keywords} onChange={(extra_keywords) => setCs({ ...cs, extra_keywords })} />
      <Button title="Kaydet" kind="primary" icon="save-outline" busy={save.isPending} onPress={() => save.mutate(cs)} />
    </Stack>
  );
}

export default function Campaign() {
  const router = useRouter();
  const qc = useQueryClient();
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);
  const [result, setResult] = useState<PrepareResult | null>(null);
  const [slugs, setSlugs] = useState<string[]>([]);
  const [consent, setConsent] = useState<PrepareResult | null>(null);
  const ai = useAiName();

  const parks = useQuery({ queryKey: ['campaign', 'parks'], queryFn: api.campaign.parks, retry: (n, e) => !is404(e) && n < 2 });
  const job = useQuery({
    queryKey: ['campaign', 'job'],
    queryFn: api.campaign.job,
    enabled: parks.isSuccess,
    retry: false,
    refetchInterval: (q) => (isRunning(q.state.data) ? 2000 : false),
  });
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings.get, enabled: parks.isSuccess });
  const running = isRunning(job.data);

  // Tarama bitince sayılar tazelenir.
  const [wasRunning, setWasRunning] = useState(false);
  useEffect(() => {
    if (wasRunning && !running) qc.invalidateQueries({ queryKey: ['campaign', 'parks'] });
    setWasRunning(running);
  }, [running, wasRunning, qc]);

  const refresh = useRefresh(() => Promise.all([parks.refetch(), job.refetch()]));
  const [showErr, setShowErr] = useState(false);
  const scan = useAction((slug: string) => api.campaign.scan(slug), { invalidate: [['campaign', 'job']] });
  const scanMany = useAction((slugs: string[]) => api.campaign.scanMany(slugs), { invalidate: [['campaign', 'job']], onSuccess: () => setShowErr(false) });
  const verify = useAction((slugs: string[]) => api.campaign.verifySites(slugs), { invalidate: [['campaign', 'job']] });
  const cancel = useAction(() => api.campaign.cancel(), { invalidate: [['campaign', 'job']] });
  const prepare = useAction((a: { slugs: string[]; use_template?: boolean }) => api.campaign.prepare(a.slugs, a.use_template ? { use_template: true } : {}), {
    invalidate: [['queue'], ['campaign', 'job']],
    onSuccess: (r, a) => {
      setSlugs(a.slugs);
      setSel(new Set());
      if (r.mode === 'needs_template_consent') {
        setConsent(r);
        return;
      }
      setConsent(null);
      setResult(r);
    },
  });
  const verifying = job.data?.kind === 'verify' ? job.data : null;
  const draft = job.data?.kind === 'draft' ? job.data : null;
  const bulk = job.data && job.data.kind !== 'draft' && isBulk(job.data) ? job.data : null;
  const bulkRunning = !!bulk && running;
  const bulkFailed = bulk && !running ? (bulk.results ?? []).filter((r) => r.error) : [];
  const draftRunning = !!draft && isRunning(draft);
  const draftEnded = !!draft && !draftRunning && result?.mode === 'ai' && ['done', 'limited', 'cancelled', 'error'].includes(draft.state);

  if (parks.isError && is404(parks.error)) {
    return (
      <Screen>
        <Empty icon="business-outline" title="Sunucu kampanyayı desteklemiyor" />
      </Screen>
    );
  }

  const list = parks.data ?? [];
  const estimate = candidateEstimate(list, sel);
  const toggle = (slug: string) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(slug)) n.delete(slug);
      else n.add(slug);
      return n;
    });

  return (
    <Screen
      refresh={refresh}
      footer={
        sel.size > 0 ? (
          <BottomBar>
            <Stack gap={space.xs} style={{ flex: 1 }}>
              <Txt variant="small" muted>{`${estimate} firma · ${ai} yazar ve inceler`}</Txt>
              <Button icon="search-outline" title={`${sel.size} parkı tara`} disabled={running} busy={scanMany.isPending} onPress={() => scanMany.mutate([...sel])} />
              <Button kind="primary" icon="mail-outline" title={`${sel.size} taslak hazırla`} disabled={running} busy={prepare.isPending} onPress={() => prepare.mutate({ slugs: [...sel] })} />
            </Stack>
          </BottomBar>
        ) : null
      }
    >
      <Row style={{ justifyContent: 'flex-end' }}>
        <Button small title="Teknokent ekle" icon="add" onPress={() => setAdding(true)} />
      </Row>
      {bulkRunning && bulk ? (
        <Stack gap={space.xs}>
          <Row>
            <Txt variant="small" weight="600" style={{ flex: 1 }} numberOfLines={1}>{bulkLine(bulk)}</Txt>
            <Button small title="Durdur" icon="stop" busy={cancel.isPending} onPress={() => cancel.mutate(undefined)} />
          </Row>
          <Bar value={bulk.done} max={bulk.total} />
        </Stack>
      ) : null}
      {bulk && !running && (bulk.results?.length ?? 0) > 0 ? (
        <Notice kind={bulkFailed.length ? 'warn' : 'ok'}>{bulkSummary(bulk)}</Notice>
      ) : null}
      {bulkFailed.length ? (
        <Stack gap={space.xs}>
          <Button small kind="ghost" title={`${bulkFailed.length} park taranamadı`} onPress={() => setShowErr(!showErr)} />
          {showErr ? bulkFailed.map((r) => <Txt key={r.slug} variant="small" muted>{`${r.name || r.slug}: ${r.error}`}</Txt>) : null}
        </Stack>
      ) : null}
      {verifying && running ? (
        <Stack gap={space.xs}>
          <Row>
            <Txt variant="small" weight="600" style={{ flex: 1 }}>{`Siteler denetleniyor ${verifying.done}/${verifying.total}`}</Txt>
            <Button small title="Durdur" icon="stop" busy={cancel.isPending} onPress={() => cancel.mutate(undefined)} />
          </Row>
          <Bar value={verifying.done} max={verifying.total} />
          {verifying.detail ? <Txt variant="tiny" muted numberOfLines={1}>{verifying.detail}</Txt> : null}
        </Stack>
      ) : null}
      {verifying && !running && verifying.detail ? <Notice kind={verifying.state === 'error' || verifying.state === 'failed' ? 'err' : 'ok'}>{verifying.detail}</Notice> : null}
      {draftRunning && draft ? (
        <Stack gap={space.xs}>
          <Row>
            <Txt variant="small" weight="600" style={{ flex: 1 }}>{`${ai} ${draft.done}/${draft.total}`}</Txt>
            <Button small title="Durdur" icon="stop" busy={cancel.isPending} onPress={() => cancel.mutate(undefined)} />
          </Row>
          <Bar value={draft.done} max={draft.total} />
          {draft.detail ? <Txt variant="tiny" muted numberOfLines={1}>{draft.detail}</Txt> : null}
        </Stack>
      ) : null}
      {draftEnded && draft ? (
        <Notice
          kind={draft.state === 'limited' || draft.state === 'error' ? 'warn' : 'ok'}
          action={<Button small title="Onay kuyruğu" onPress={() => router.push(QUEUE_HREF)} />}
        >
          {[draftDoneLine(draft, result?.skipped ?? {}), draft.result?.reason || draft.error].filter(Boolean).join('\n')}
        </Notice>
      ) : null}
      {draftEnded && draft?.state === 'limited' && slugs.length ? (
        <Button title="Kalanı hazırla" icon="mail-outline" busy={prepare.isPending} onPress={() => prepare.mutate({ slugs })} />
      ) : null}
      {result && (result.mode !== 'ai' || result.job_id == null) ? (
        <Notice kind="ok" action={<Button small title="Onay kuyruğu" onPress={() => router.push(QUEUE_HREF)} />}>
          {prepareLine(result)}
        </Notice>
      ) : null}
      {job.data && job.data.kind !== 'draft' && !running && (job.data.state === 'error' || job.data.state === 'failed') && job.data.error ? <Notice kind="err">{job.data.error}</Notice> : null}
      {parks.isLoading ? (
        <Loading />
      ) : parks.isError ? (
        <ErrorBox error={parks.error} onRetry={() => parks.refetch()} />
      ) : list.length === 0 ? (
        <Empty icon="business-outline" title="Teknokent yok" />
      ) : (
        <View>
          {list.map((p) => (
            <ParkRow
              key={p.slug}
              p={p}
              parks={list}
              selected={sel.has(p.slug)}
              onToggle={() => toggle(p.slug)}
              job={job.data}
              busy={running || scan.isPending}
              onScan={() => scan.mutate(p.slug)}
              onCancel={() => cancel.mutate(undefined)}
              canceling={cancel.isPending}
            />
          ))}
        </View>
      )}
      {parks.isSuccess && list.length > 0 ? (
        <UnverifiedSites
          slugs={[...sel]}
          running={running}
          busy={verify.isPending}
          onVerify={() => verify.mutate([...sel])}
          onChanged={() => qc.invalidateQueries({ queryKey: ['campaign', 'parks'] })}
        />
      ) : null}
      <SectionTitle>Kampanya ayarları</SectionTitle>
      {settings.data ? <CampaignSettingsCard data={settings.data} /> : settings.isError ? <ErrorBox error={settings.error} onRetry={() => settings.refetch()} /> : parks.isSuccess ? <Loading rows={1} /> : null}
      <AddParkSheet visible={adding} onClose={() => setAdding(false)} />
      <TemplateConsentSheet consent={consent} busy={prepare.isPending} onAccept={() => prepare.mutate({ slugs, use_template: true })} onClose={() => setConsent(null)} />
    </Screen>
  );
}
