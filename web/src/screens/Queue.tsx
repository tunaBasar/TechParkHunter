import { useCallback, useMemo, useState } from 'react';
import { FlatList, Linking, ScrollView, StyleSheet, View } from 'react-native';
import { READABLE, useWide } from '@/lib/layout';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import type { QueueItem, QueueProgress } from '@/api/schemas';
import { fmtDateTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space, useTheme } from '@/theme';
import { BottomBar, Button, Checkbox, Chip, ConfirmSheet, Empty, ErrorBox, Field, IconButton, Loading, Notice, Pill, Row, Sheet, Stack, Toggle, Txt, type Tone } from '@/ui';
import { useToast } from '@/ui/Toast';
import { HumanizeReview, runHumanizeBatch, type HumanizeEntry } from './HumanizeReview';

const NOTE_LIMIT = 300;
type QType = 'email' | 'linkedin_invite';
const STATUS: Record<string, [string, Tone]> = {
  draft: ['Taslak', 'skip'],
  approved: ['Sırada', 'info'],
  sending: ['Gönderiliyor', 'info'],
  failed: ['Hata', 'danger'],
  sent: ['Gönderildi', 'apply'],
  replied: ['Cevap geldi', 'apply'],
  bounced: ['Geri döndü', 'danger'],
};
/** Kampanya taslağının durumu: "Şablon", "İncelendi", "İncelendi · 2 düzeltme". */
export function reviewLabel(r: Pick<QueueItem, 'campaign' | 'draft_source' | 'review'>): string {
  if (!r.campaign) return '';
  if (r.draft_source === 'template' || !r.review) return 'Şablon';
  return r.review.revised ? `İncelendi · ${r.review.issues.length} düzeltme` : 'İncelendi';
}

function ReviewMark({ r }: { r: QueueItem }) {
  const [open, setOpen] = useState(false);
  const label = reviewLabel(r);
  if (!label) return null;
  const issues = r.review?.issues ?? [];
  return (
    <Stack gap={space.xs}>
      {issues.length ? <Chip label={label} icon={open ? 'chevron-up' : 'chevron-down'} selected={open} onPress={() => setOpen(!open)} /> : <Pill label={label} tone={label === 'Şablon' ? 'skip' : 'info'} />}
      {open
        ? issues.map((x, i) => (
            <Txt key={i} variant="tiny" muted>{`· ${x}`}</Txt>
          ))
        : null}
    </Stack>
  );
}

const isEditable = (r: QueueItem) => r.status === 'draft' || r.status === 'failed';

function ProgressBar({ value, max }: { value: number; max: number }) {
  const { c } = useTheme();
  const pct = max > 0 ? Math.round((value / max) * 100) : 0;
  return (
    <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max, now: value }} style={{ height: 4, borderRadius: 2, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
    </View>
  );
}

export function EmailRetryNotice({ retry, busy, onRetry }: { retry: NonNullable<QueueProgress['email_retry']>; busy?: boolean; onRetry: () => void }) {
  const next = fmtDateTime(retry.next_attempt_at);
  const last = fmtDateTime(retry.last_attempt_at);
  const text = `Mail gönderilemedi: ${retry.error}${next ? ` ${next} tekrar denenecek.` : ''}${retry.attempts ? ` (${retry.attempts}. deneme${last ? `, son deneme ${last}` : ''})` : ''}`;
  return (
    <Notice kind="warn" action={<Button small title="Şimdi tekrar dene" busy={busy} onPress={onRetry} />}>
      {text}
    </Notice>
  );
}

export function QueueCard({ r, selected, onToggle, onEdit, onRemove, onUnapprove, onHumanize, onRevert, humanizing, onConfirmSite, confirmingSite }: { r: QueueItem; selected: boolean; onToggle: () => void; onEdit: () => void; onRemove: () => void; onUnapprove: () => void; onHumanize?: () => void; onRevert?: () => void; humanizing?: boolean; onConfirmSite?: () => void; confirmingSite?: boolean }) {
  const editable = isEditable(r);
  const [label, tone] = STATUS[r.status] ?? [r.status, 'skip'];
  const { c } = useTheme();
  return (
    <View style={{ paddingVertical: space.md, gap: space.sm, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      <Row style={{ alignItems: 'flex-start' }}>
        {editable ? <Checkbox checked={selected} onChange={onToggle} label={`${r.company} taslağını seç`} /> : <View style={{ width: 24 }} />}
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt variant="title" numberOfLines={1}>
            {r.company || 'Şirket'}
          </Txt>
          <Txt variant="small" muted numberOfLines={1}>
            {r.to || r.to_addr || r.contact_name}
            {r.contact_title ? `, ${r.contact_title}` : ''}
          </Txt>
        </View>
        <Pill label={label} tone={tone} />
      </Row>
      {r.job_title ? <Txt variant="tiny" muted>{`İlan: ${r.job_title}`}</Txt> : null}
      <ReviewMark r={r} />
      {r.subject ? <Txt variant="small" weight="600">{r.subject}</Txt> : null}
      <Txt variant="small" muted numberOfLines={3}>
        {r.body || (r.type === 'linkedin_invite' ? 'Notsuz davet' : '')}
      </Txt>
      <Row style={{ flexWrap: 'wrap' }}>
        {r.attachment_name ? <Pill label={`Ek: ${r.attachment_name}`} tone="primary" /> : null}
        {r.type === 'linkedin_invite' && r.without_note ? <Pill label="Notsuz gönderilecek" tone="maybe" /> : null}
        {r.sent_at ? <Txt variant="tiny" muted>{`Gönderildi: ${fmtDateTime(r.sent_at)}`}</Txt> : null}
      </Row>
      {editable && r.type === 'email' ? (
        <Row style={{ flexWrap: 'wrap' }}>
          <Button small title="Humanize et" icon="sparkles-outline" busy={humanizing} onPress={() => onHumanize?.()} />
          {r.can_revert ? <Button small title="Geri al" icon="arrow-undo-outline" onPress={() => onRevert?.()} /> : null}
        </Row>
      ) : null}
      {r.error ? <Notice kind={r.status === 'approved' || r.status === 'sending' ? 'warn' : 'err'}>{r.status === 'approved' || r.status === 'sending' ? `Bekliyor: ${r.error}` : r.error}</Notice> : null}
      {r.unverified_site ? (
        <Notice kind="warn" action={r.tk_company_id != null && onConfirmSite ? <Button small title="Siteyi onayla" busy={confirmingSite} onPress={onConfirmSite} /> : undefined}>
          Alıcı doğrulanmamış bir siteden geldi.
        </Notice>
      ) : null}
      {r.warnings.map((w) => (
        <Notice key={w} kind="warn">
          {w}
        </Notice>
      ))}
      <Row gap={0} style={{ justifyContent: 'flex-end' }}>
        {r.profile_url ? <IconButton icon="open-outline" label="Profili aç" onPress={() => Linking.openURL(r.profile_url)} /> : null}
        {editable ? <IconButton icon="create-outline" label={`${r.company} taslağını düzenle`} onPress={onEdit} /> : null}
        {r.status === 'approved' ? <IconButton icon="arrow-undo-outline" label={`${r.company} onayını geri al`} onPress={onUnapprove} /> : null}
        {editable || r.status === 'approved' ? <IconButton icon="trash-outline" color="danger" label={`${r.company} taslağını sil`} onPress={onRemove} /> : null}
      </Row>
    </View>
  );
}

export default function Queue() {
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const params = useLocalSearchParams<{ kampanya?: string }>();
  const [type, setType] = useState<QType>('email');
  const [campaign, setCampaign] = useState(params.kampanya === '1');
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [edit, setEdit] = useState<QueueItem | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [del, setDel] = useState<QueueItem | null>(null);
  const [review, setReview] = useState<{ key: number; entries: HumanizeEntry[] } | null>(null);
  const [hBusy, setHBusy] = useState<number[]>([]);
  const [hProg, setHProg] = useState<[number, number] | null>(null);
  const wide = useWide();
  const { c } = useTheme();

  const prog = useQuery({
    queryKey: ['queue', 'progress'],
    queryFn: api.queue.progress,
    refetchInterval: (q) => (q.state.data && (q.state.data.queued > 0 || q.state.data.running || q.state.data.email_retry) ? 5000 : false),
  });
  const p = prog.data;
  const active = !!p && (p.queued > 0 || p.running);
  const list = useQuery({ queryKey: ['queue', type, campaign], queryFn: () => api.queue.list(type, campaign && type === 'email'), refetchInterval: active ? 5000 : false });
  const refresh = useRefresh(useCallback(() => Promise.all([list.refetch(), prog.refetch()]), [list, prog]));

  const rows = useMemo(() => (list.data ?? []).filter((r) => !campaign || type !== 'email' || r.campaign), [list.data, campaign, type]);
  const drafts = rows.filter(isEditable);
  const chosen = drafts.filter((r) => sel.has(r.id));
  const allSel = drafts.length > 0 && chosen.length === drafts.length;
  const lim = p?.limits?.[type];
  const inv = [['queue']];

  const toggle = (id: number) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const approve = useAction(() => api.queue.approve(chosen.map((r) => r.id)), {
    invalidate: inv,
    onSuccess: (res) => {
      if (res.queued) toast(`${res.queued} taslak gönderim sırasına alındı. Limitli ve aralıklı gönderilir.`);
      if (res.rejected.length) toast(`${res.rejected.length} taslak onaylanmadı: ${res.rejected[0].reason}`, 'err');
      if (res.progress) qc.setQueryData(['queue', 'progress'], res.progress);
      setSel(new Set());
      setConfirm(false);
    },
  });
  const save = useAction(
    (e: QueueItem) =>
      api.queue.patch(e.id, e.type === 'email' ? { subject: e.subject, body: e.body, to_addr: e.to_addr } : { body: e.body, without_note: e.without_note }),
    { ok: 'Kaydedildi', invalidate: inv, onSuccess: () => setEdit(null) },
  );
  const remove = useAction((r: QueueItem) => api.queue.remove(r.id), {
    ok: 'Silindi.',
    invalidate: inv,
    onSuccess: (_, r) => {
      setDel(null);
      setSel((s) => {
        const n = new Set(s);
        n.delete(r.id);
        return n;
      });
    },
  });
  const unapprove = useAction((r: QueueItem) => api.queue.patch(r.id, { status: 'draft' }), { ok: 'Onay geri alındı.', invalidate: inv });
  const humanize = async (items: QueueItem[]) => {
    setHBusy(items.map((r) => r.id));
    setHProg([0, items.length]);
    const entries = await runHumanizeBatch(items, undefined, (k, n) => setHProg([k, n]));
    setHBusy([]);
    setHProg(null);
    setReview({ key: Date.now(), entries });
  };
  const revert = useAction((r: QueueItem) => api.queue.revert(r.id), { ok: 'Önceki metne dönüldü.', invalidate: inv });
  const confirmSite = useAction((r: QueueItem) => api.campaign.confirmSite(r.tk_company_id as string | number), {
    ok: 'Site onaylandı. Taslağı yeniden onaylayabilirsin.',
    invalidate: [['queue'], ['campaign']],
  });
  const retryNow = useAction(() => api.queue.retryNow(), {
    invalidate: inv,
    onSuccess: (res) => qc.setQueryData(['queue', 'progress'], res),
  });
  const resume = useAction(() => api.queue.resumeLinkedin(), { ok: 'LinkedIn gönderimi yeniden açıldı.', invalidate: inv });

  const editor = (
    <>
        {edit ? (
          <>
            {edit.type === 'email' ? (
              <>
                <Field label="Alıcı" value={edit.to_addr} onChangeText={(to_addr) => setEdit({ ...edit, to_addr })} keyboardType="email-address" autoCapitalize="none" />
                <Field label="Konu" value={edit.subject} onChangeText={(subject) => setEdit({ ...edit, subject })} />
              </>
            ) : null}
            <Field
              label={edit.type === 'email' ? 'Metin' : 'Bağlantı notu'}
              multiline
              style={{ minHeight: 200 }}
              value={edit.body}
              maxLength={edit.type === 'email' ? undefined : NOTE_LIMIT}
              onChangeText={(body) => setEdit({ ...edit, body })}
              hint={edit.type !== 'email' ? `${edit.body.length} / ${NOTE_LIMIT}` : undefined}
            />
            {edit.type === 'linkedin_invite' ? (
              <Row>
                <Toggle value={edit.without_note} onChange={(without_note) => setEdit({ ...edit, without_note })} label="Notsuz gönder" />
                <Txt variant="small" style={{ flex: 1 }}>
                  Notsuz gönder
                </Txt>
              </Row>
            ) : null}
            <Button title="Kaydet" kind="primary" icon="save-outline" busy={save.isPending} onPress={() => save.mutate(edit)} />
          </>
        ) : null}
    </>
  );

  const header = (
    <Stack style={{ marginBottom: space.md }}>
      {p?.linkedin_pause ? (
        <Notice kind="err" action={<Button small title="Devam et" busy={resume.isPending} onPress={() => resume.mutate(undefined)} />}>
          {`LinkedIn gönderimi durduruldu. ${p.linkedin_pause.message} Bekleyen davetler ${fmtDateTime(p.linkedin_pause.until)} tarihine kadar beklemede.`}
        </Notice>
      ) : null}
      {p?.login_wall && !p.linkedin_pause ? (
        <Notice kind="warn">
          LinkedIn oturumu kapalı
        </Notice>
      ) : null}
      {p?.note_quota_exhausted && type === 'linkedin_invite' ? (
        <Notice kind="warn">LinkedIn not hakkı bitti. Taslakta "Notsuz gönder"i aç.</Notice>
      ) : null}
      {type === 'email' && p?.email_retry ? <EmailRetryNotice retry={p.email_retry} busy={retryNow.isPending} onRetry={() => retryNow.mutate(undefined)} /> : null}
      {active && p && p.total > 0 ? (
        <Stack gap={space.sm}>
          <Txt variant="small" weight="600">{`Gönderim sürüyor: ${p.sent} / ${p.total}`}</Txt>
          <ProgressBar value={p.sent} max={p.total} />
          {!p.email_retry && p.next_send_at ? <Txt variant="tiny" muted>{`Sıradaki mail yaklaşık ${fmtDateTime(p.next_send_at)}`}</Txt> : null}
          {!p.email_retry && p.last_sent_at ? <Txt variant="tiny" muted>{`Son gönderim ${fmtDateTime(p.last_sent_at)}`}</Txt> : null}
        </Stack>
      ) : null}
      <Row>
        <Chip label="Mail" icon="mail-outline" selected={type === 'email'} onPress={() => { setType('email'); setSel(new Set()); }} />
        <Chip label="LinkedIn daveti" icon="person-add-outline" selected={type === 'linkedin_invite'} onPress={() => { setType('linkedin_invite'); setSel(new Set()); }} />
        {type === 'email' ? <Chip label="Kampanya" icon="business-outline" selected={campaign} onPress={() => { setCampaign(!campaign); setSel(new Set()); }} /> : null}
      </Row>
      {lim ? (
        <Stack gap={4}>
          <Txt variant="small" muted>
            {`Bugün: ${lim.sent} / ${lim.limit} gönderildi${lim.remaining === 0 ? ', sınır doldu' : `, ${lim.remaining} kaldı`}`}
          </Txt>
          <ProgressBar value={lim.sent} max={Math.max(lim.limit, 1)} />
        </Stack>
      ) : null}
      {type === 'linkedin_invite' ? (
        <Notice kind="warn" icon="logo-linkedin">
          Davetler senin LinkedIn hesabından gider.
        </Notice>
      ) : null}
      {drafts.length > 0 ? (
        <Row>
          <Checkbox checked={allSel} onChange={() => setSel(allSel ? new Set() : new Set(drafts.map((r) => r.id)))} label="Tümünü seç" />
          <Txt variant="small">{`Tümünü seç (${drafts.length})`}</Txt>
        </Row>
      ) : null}
    </Stack>
  );

  const listView = (
      <FlatList
        data={list.isLoading || list.isError ? [] : rows}
        keyExtractor={(r) => String(r.id)}
        renderItem={({ item }) => (
          <QueueCard r={item} selected={sel.has(item.id)} onToggle={() => toggle(item.id)} onEdit={() => setEdit({ ...item })} onRemove={() => setDel(item)} onUnapprove={() => unapprove.mutate(item)} onHumanize={() => humanize([item])} onRevert={() => revert.mutate(item)} humanizing={hBusy.includes(item.id)} onConfirmSite={() => confirmSite.mutate(item)} confirmingSite={confirmSite.isPending} />
        )}
        ItemSeparatorComponent={() => <View style={{ height: space.md }} />}
        contentContainerStyle={styles.list}
        ListHeaderComponent={header}
        refreshControl={refresh}
        ListEmptyComponent={
          list.isLoading ? (
            <Loading />
          ) : list.isError ? (
            <ErrorBox error={list.error} onRetry={() => list.refetch()} />
          ) : (
            <Empty icon="paper-plane-outline" title="Onay bekleyen taslak yok" />
          )
        }
      />
  );

  return (
    <View style={{ flex: 1 }}>
      {wide ? (
        <View style={{ flex: 1, flexDirection: 'row' }}>
          <View style={{ width: 480, borderRightWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>{listView}</View>
          <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space.xl, gap: space.md, maxWidth: READABLE }}>
            {edit ? (
              <>
                <Row>
                  <Txt variant="h2" style={{ flex: 1 }}>{`Taslağı düzenle, ${edit.company}`}</Txt>
                  <IconButton icon="close" label="Düzenlemeyi kapat" onPress={() => setEdit(null)} />
                </Row>
                {editor}
              </>
            ) : (
              <Empty icon="create-outline" title="Taslak seçilmedi" />
            )}
          </ScrollView>
        </View>
      ) : (
        listView
      )}
      {chosen.length > 0 ? (
        <BottomBar>
          {type === 'email' ? (
            <Button style={{ flex: 1 }} icon="sparkles-outline" busy={!!hProg} title={hProg ? `Humanize ediliyor ${hProg[0]}/${hProg[1]}` : `Seçilenleri humanize et (${chosen.filter((r) => r.type === 'email').length})`} onPress={() => humanize(chosen.filter((r) => r.type === 'email'))} />
          ) : null}
          <Button style={{ flex: 1 }} kind="primary" icon="send" title={`Onayla ve gönder (${chosen.length})`} onPress={() => setConfirm(true)} />
        </BottomBar>
      ) : null}

      <ConfirmSheet
        visible={confirm}
        title="Seçilenleri onayla ve gönder"
        text={'Gönderilen mesaj geri alınamaz.'}
        confirmLabel={`Onayla ve gönder (${chosen.length})`}
        busy={approve.isPending}
        onClose={() => setConfirm(false)}
        onConfirm={() => approve.mutate(undefined)}
      />
      <ConfirmSheet visible={!!del} danger title="Taslak silinsin mi?" text={del?.company ?? ''} confirmLabel="Sil" busy={remove.isPending} onClose={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
      <Sheet visible={!!review || !!hProg} title="Humanize sonucu" onClose={() => setReview(null)}>
        {hProg ? <Txt variant="small">{`İlerleme ${hProg[0]}/${hProg[1]}`}</Txt> : review ? <HumanizeReview key={review.key} entries={review.entries} onClose={() => setReview(null)} /> : null}
      </Sheet>
      {!wide ? (
        <Sheet visible={!!edit} title="Taslağı düzenle" onClose={() => setEdit(null)}>
          {editor}
        </Sheet>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({ list: { padding: space.lg, paddingBottom: 140 } });
