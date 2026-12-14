/** Site profilleri: LinkedIn, Indeed, Kariyer.net profilini Hayat Belgesinden alan alan hazırlar. Kaydet'e kullanıcı basar. */
import { useState } from 'react';
import { Platform, View } from 'react-native';
import { router, type Href } from 'expo-router';
import * as Clipboard from 'expo-clipboard';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Chip, ConfirmSheet, Loading, Notice, Row, Screen, Section, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { space } from '@/theme';
import { useAiName } from '@/lib/ai';
import { errorLine, profilesApi } from './api';
import { cardText, PROFILE_SITES, SITE_LABEL, sectionsOf, type EntryCard, type ProfilePack, type ProfileSite } from './logic';

export const CV_SCREEN = '/hayat-belgesi' as Href;

export default function ProfilesScreen() {
  const [site, setSite] = useState<ProfileSite>('linkedin');
  return (
    <Screen>
      <Row style={{ flexWrap: 'wrap' }}>
        {PROFILE_SITES.map((s) => (
          <Chip key={s} label={SITE_LABEL[s]} selected={s === site} onPress={() => setSite(s)} />
        ))}
      </Row>
      <SitePanel key={site} site={site} />
    </Screen>
  );
}

function SitePanel({ site }: { site: ProfileSite }) {
  const qc = useQueryClient();
  const toast = useToast();
  const ai = useAiName();
  const key = ['site-profile', site];
  const q = useQuery({
    queryKey: key,
    queryFn: async () => {
      const r = await profilesApi.get(site);
      if (r.ok) return r.data;
      if (r.status === 404) return null;
      throw new Error(errorLine(r.status, r.detail));
    },
    retry: false,
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [ask, setAsk] = useState(false);
  const [removing, setRemoving] = useState(false);

  const prepare = async () => {
    setBusy(true);
    setErr(null);
    const r = await profilesApi.prepare(site);
    setBusy(false);
    if (!r.ok) return setErr(errorLine(r.status, r.detail));
    qc.setQueryData(key, r.data);
  };

  const remove = async () => {
    setRemoving(true);
    const r = await profilesApi.remove(site);
    setRemoving(false);
    setAsk(false);
    if (!r.ok && r.status !== 404) return toast('Silinemedi.');
    qc.setQueryData(key, null);
  };

  const copy = async (label: string, text: string) => {
    await Clipboard.setStringAsync(text);
    toast(`${label} kopyalandı.`);
  };

  const pack = q.data ?? null;
  return (
    <View style={{ gap: space.md }}>
      <View style={{ gap: space.xs }}>
        <Button kind="primary" icon="sparkles-outline" title={pack ? 'Yeniden hazırla' : 'Hazırla'} busy={busy} onPress={prepare} testID="prepare" />
        <Txt variant="small" muted>
          {busy ? `${ai} hazırlıyor.` : `${ai} hazırlar. Tek çağrı.`}
        </Txt>
        {err ? (
          <View testID="prepare-error">
            <Txt variant="small" color="danger" numberOfLines={1}>
              {err}
            </Txt>
          </View>
        ) : null}
      </View>
      {q.isLoading ? <Loading rows={2} /> : null}
      {q.error ? <Notice kind="err">{(q.error as Error).message}</Notice> : null}
      {pack ? <PackView site={site} pack={pack} copy={copy} onDelete={() => setAsk(true)} /> : null}
      <ConfirmSheet
        visible={ask}
        title="Silinsin mi?"
        text={`${SITE_LABEL[site]} için hazırlanan metinler silinir.`}
        confirmLabel="Sil"
        danger
        busy={removing}
        onConfirm={remove}
        onClose={() => setAsk(false)}
      />
    </View>
  );
}

function PackView({ site, pack, copy, onDelete }: { site: ProfileSite; pack: ProfilePack; copy: (l: string, t: string) => void; onDelete: () => void }) {
  const s = sectionsOf(site, pack.fields);
  const open = () => router.push({ pathname: '/site-profilleri/tarayici', params: { site } } as unknown as Href);
  return (
    <View style={{ gap: space.md }}>
      {pack.cv.available ? (
        <Notice kind="info">CV dosyası dosya alanına eklenir.</Notice>
      ) : (
        <Notice kind="warn" action={<Button small title="CV ekranı" onPress={() => router.push(CV_SCREEN)} />}>
          {pack.cv.reason || 'Önce CV oluştur.'}
        </Notice>
      )}
      {Platform.OS === 'web' ? (
        <Txt variant="small" muted>Siteyi açmak yalnız Android uygulamasında.</Txt>
      ) : (
        <Button icon="open-outline" title="Siteyi aç" onPress={open} testID="open-site" />
      )}
      {s.texts.map((t) => (
        <Section key={t.key} title={t.label} right={<Button small kind="ghost" title="Kopyala" onPress={() => copy(t.label, t.text)} />}>
          <Txt selectable>{t.text}</Txt>
        </Section>
      ))}
      {s.experiences.length ? <Cards title="Deneyim" items={s.experiences} copy={copy} /> : null}
      {s.education.length ? <Cards title="Eğitim" items={s.education} copy={copy} /> : null}
      {s.skills.length ? (
        <Section title="Beceriler" right={<Button small kind="ghost" title="Kopyala" onPress={() => copy('Beceriler', s.skills.join(', '))} />}>
          <Txt selectable>{s.skills.join(', ')}</Txt>
        </Section>
      ) : null}
      {s.languages.length ? (
        <Section title="Yabancı diller" right={<Button small kind="ghost" title="Kopyala" onPress={() => copy('Diller', s.languages.join(', '))} />}>
          <Txt selectable>{s.languages.join(', ')}</Txt>
        </Section>
      ) : null}
      {pack.removed.length ? (
        <Txt variant="small" muted>{`${pack.removed.length} cümle Hayat Belgesinde olmadığı için çıkarıldı.`}</Txt>
      ) : null}
      <Button kind="ghost" icon="trash-outline" title="Sil" onPress={onDelete} testID="delete" />
    </View>
  );
}

function Cards({ title, items, copy }: { title: string; items: EntryCard[]; copy: (l: string, t: string) => void }) {
  return (
    <Section title={title}>
      <View style={{ gap: space.sm }}>
        {items.map((c, i) => (
          <Card key={i}>
            <Row style={{ alignItems: 'flex-start' }}>
              <View style={{ flex: 1, gap: 2 }}>
                <Txt weight="600">{c.title || title}</Txt>
                {c.sub ? <Txt variant="small">{c.sub}</Txt> : null}
                {c.dates ? <Txt variant="small" muted>{c.dates}</Txt> : null}
              </View>
              <Button small kind="ghost" title="Kopyala" onPress={() => copy(title, cardText(c))} />
            </Row>
            {c.text ? <Txt selectable style={{ marginTop: space.xs }}>{c.text}</Txt> : null}
          </Card>
        ))}
      </View>
    </Section>
  );
}
