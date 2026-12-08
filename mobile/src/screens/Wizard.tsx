import { useState } from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import type { Provider } from '@/api/schemas';
import { useAuth } from '@/lib/auth';
import { errMsg, fmtSize } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { DOC_TYPES, pickFile } from '@/lib/pick';
import { space, useTheme } from '@/theme';
import { Button, Card, Field, ListRow, Notice, Screen, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import ProviderForm from './ProviderForm';
import { SourceRow } from './Sources';

export const STEPS = ['Yapay zeka', 'Hayat Belgesi', 'Arama Profili', 'Kaynaklar'];

function Steps({ step }: { step: number }) {
  const { c } = useTheme();
  return (
    <View accessible accessibilityLabel={`Adım ${step + 1} / ${STEPS.length}: ${STEPS[step]}`} style={{ gap: space.xs }}>
      <View style={{ flexDirection: 'row', gap: 6 }}>
        {STEPS.map((s, i) => (
          <View key={s} style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: i <= step ? c.primary : c.border }} />
        ))}
      </View>
      <Txt variant="tiny" muted>{`Adım ${step + 1} / ${STEPS.length} · ${STEPS[step]}`}</Txt>
    </View>
  );
}

/** İlk kurulum sihirbazı (web Wizard.jsx karşılığı): sağlayıcı, belge, profil, kaynaklar. */
export default function Wizard() {
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const { clearFresh } = useAuth();
  const [step, setStep] = useState(0);
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });
  const docs = useQuery({ queryKey: ['docs'], queryFn: api.knowledge.docs });
  const profile = useQuery({ queryKey: ['profile'], queryFn: api.profile.get });
  const sources = useQuery({ queryKey: ['sources'], queryFn: api.jobs.sources });
  const [text, setText] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const hasProvider = (providers.data ?? []).length > 0;
  const hasDoc = (docs.data ?? []).length > 0;
  const profileText = text ?? profile.data?.text ?? '';

  async function onAdded(p: Provider) {
    try {
      await api.ai.preset(p.id);
    } catch {
      // sonra Sağlayıcılar ekranından atanır
    }
    toast('Sağlayıcı eklendi, önerilen model dağılımıyla tüm görevlere atandı.');
    await qc.invalidateQueries({ queryKey: ['providers'] });
    await qc.invalidateQueries({ queryKey: ['routing'] });
  }
  async function upload() {
    try {
      const f = await pickFile(DOC_TYPES);
      if (!f) return;
      setUploading(true);
      await api.knowledge.upload(f);
      await docs.refetch();
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setUploading(false);
    }
  }
  const saveProfile = useAction(() => api.profile.put(profileText), { invalidate: [['profile']], onSuccess: () => setStep(3) });
  const toggle = useAction(({ id, enabled }: { id: string; enabled: boolean }) => api.jobs.setSource(id, { enabled }), { invalidate: [['sources']] });
  const finish = () => {
    clearFresh();
    router.replace('/');
  };

  const back = step > 0 ? <Button title="Geri" kind="ghost" icon="arrow-back" onPress={() => setStep(step - 1)} /> : null;

  return (
    <Screen>
      <Steps step={step} />
      {step === 0 ? (
        <>
          <Txt variant="h1">Yapay zeka sağlayıcısı ekle</Txt>
          <Txt muted>Varsayılan sağlayıcı yok. Kendi anahtarınla ya da aboneliğinle bir tane ekle. Sonra Sağlayıcılar ekranından görev bazında değiştirebilirsin.</Txt>
          {hasProvider ? <Notice kind="ok">{`Ekli: ${providers.data!.map((p) => p.label).join(', ')}. İstersen bir tane daha ekleyebilir ya da devam edebilirsin.`}</Notice> : null}
          <Card>
            <ProviderForm onAdded={onAdded} />
          </Card>
          <Button title="Devam" kind="primary" disabled={!hasProvider} onPress={() => setStep(1)} />
          {!hasProvider ? <Txt variant="tiny" muted>Devam etmek için bir sağlayıcı ekle.</Txt> : null}
          <Button title="Şimdilik atla" kind="ghost" onPress={() => setStep(1)} />
        </>
      ) : null}
      {step === 1 ? (
        <>
          <Txt variant="h1">Hayat Belgeni yükle</Txt>
          <Txt muted>Yaptığın her şeyin anlatıldığı belge: .md, .txt ya da .pdf. CV ve cover letter yalnızca bu belgedeki bilgilerle yazılır.</Txt>
          <Button title="Dosya seç" icon="cloud-upload-outline" busy={uploading} onPress={upload} />
          <Card style={hasDoc ? { paddingVertical: 0 } : undefined}>
            {!hasDoc ? <Txt variant="small" muted>Henüz dosya yok.</Txt> : null}
            {(docs.data ?? []).map((d) => (
              <ListRow key={String(d.id)} icon="document-outline" title={d.filename} subtitle={fmtSize(d.size)} />
            ))}
          </Card>
          <Button title="Devam" kind="primary" disabled={!hasDoc} onPress={() => setStep(2)} />
          <Button title="Şimdilik atla" kind="ghost" onPress={() => setStep(2)} />
        </>
      ) : null}
      {step === 2 ? (
        <>
          <Txt variant="h1">Arama Profili</Txt>
          <Txt muted>Ne aradığını düz yazıyla anlat: şehir, maaş beklentisi, başlangıç tarihi, hariç tutulacak şirketler, yazım tarzı. Her yapay zeka işine eklenir.</Txt>
          <Field label="Arama Profili metni" multiline style={{ minHeight: 200 }} value={profileText} onChangeText={setText} placeholder="Örn: Ankara ve uzaktan. Junior pozisyonlar. Savunma sanayi hariç." />
          <Button title="Kaydet ve devam" kind="primary" busy={saveProfile.isPending} onPress={() => saveProfile.mutate(undefined)} />
          <Button title="Şimdilik atla" kind="ghost" onPress={() => setStep(3)} />
        </>
      ) : null}
      {step === 3 ? (
        <>
          <Txt variant="h1">Kaynakları aç</Txt>
          <Txt muted>İlanların toplanacağı siteler. Girişli kaynakların oturumu sunucudaki tarayıcıda açılır; girişi sonra Kaynaklar ekranından yaparsın.</Txt>
          <Card style={{ paddingVertical: 0 }}>
            {sources.isError ? <Notice kind="err">{errMsg(sources.error)}</Notice> : null}
            {(sources.data?.sources ?? []).map((s) => (
              <SourceRow key={s.id} s={s} onToggle={(enabled) => toggle.mutate({ id: s.id, enabled })} />
            ))}
          </Card>
          <Button title="Kurulumu bitir" kind="primary" icon="checkmark-done" onPress={finish} />
        </>
      ) : null}
      {back}
    </Screen>
  );
}
