import { useState } from 'react';
import { View } from 'react-native';
import { useRouter } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import type { Provider } from '@/api/schemas';
import { markSetupDone } from '@/lib/setup';
import { errMsg, fmtSize } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { DOC_TYPES, pickFile } from '@/lib/pick';
import { space, useTheme } from '@/theme';
import { Button, Card, Field, ListRow, Notice, Screen, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import ProviderForm from './ProviderForm';
import CvCard from '@/features/cv/CvCard';
import ClaudeConnect from '@/features/desktop/ClaudeConnect';
import Applicant from './Applicant';
import { SearchPlanCard } from '@/features/searchplan/SearchPlanCard';

export const STEPS = ['Sağlayıcı', 'Hayat Belgesi', 'Mevcut CV', 'Başvuran bilgileri', 'Arama planı', "Claude Desktop'a bağla"];

function Steps({ step }: { step: number }) {
  const { c } = useTheme();
  return (
    <View accessible accessibilityLabel={`Adım ${step + 1} / ${STEPS.length}: ${STEPS[step]}`} style={{ gap: space.xs }}>
      <View style={{ flexDirection: 'row', gap: 6 }}>
        {STEPS.map((s, i) => (
          <View key={s} style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: i <= step ? c.primary : c.border }} />
        ))}
      </View>
      <Txt variant="tiny" muted>{`Adım ${step + 1} / ${STEPS.length}, ${STEPS[step]}`}</Txt>
    </View>
  );
}

/** İlk kurulum sihirbazı: sağlayıcı, belge, mevcut CV, başvuran bilgileri, arama planı ve Claude Desktop. */
export default function Wizard() {
  const router = useRouter();
  const toast = useToast();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers });
  const docs = useQuery({ queryKey: ['docs'], queryFn: api.knowledge.docs });
  const [uploading, setUploading] = useState(false);

  const hasProvider = (providers.data ?? []).length > 0;
  const hasDoc = (docs.data ?? []).length > 0;

  async function onAdded(p: Provider) {
    try {
      await api.ai.preset(p.id);
    } catch {
      // sonra Sağlayıcılar ekranından atanır
    }
    toast('Sağlayıcı eklendi');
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
  const finish = () => {
    void markSetupDone().then(() => router.replace('/'));
  };

  const back = step > 0 ? <Button title="Geri" kind="ghost" icon="arrow-back" onPress={() => setStep(step - 1)} /> : null;

  return (
    <Screen>
      <Steps step={step} />
      {step === 0 ? (
        <>
          <Txt variant="h1">Sağlayıcı</Txt>
          {hasProvider ? <Notice kind="ok">{`Ekli: ${providers.data!.map((p) => p.label).join(', ')}`}</Notice> : null}
          <Card>
            <ProviderForm onAdded={onAdded} />
          </Card>
          <Button title="Devam" kind="primary" disabled={!hasProvider} onPress={() => setStep(1)} />
          <Button title="Şimdilik atla" kind="ghost" onPress={() => setStep(1)} />
        </>
      ) : null}
      {step === 1 ? (
        <>
          <Txt variant="h1">Hayat Belgesi</Txt>
          <Txt muted>.md, .txt ya da .pdf</Txt>
          <Button title="Dosya seç" icon="cloud-upload-outline" busy={uploading} onPress={upload} />
          <Card style={hasDoc ? { paddingVertical: 0 } : undefined}>
            {!hasDoc ? <Txt variant="small" muted>Dosya yok</Txt> : null}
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
          <Txt variant="h1">Mevcut CV</Txt>
          <CvCard />
          <Button title="Devam" kind="primary" onPress={() => setStep(3)} />
        </>
      ) : null}
      {step === 3 ? (
        <>
          <Txt variant="h1">Başvuran bilgileri</Txt>
          <Applicant embedded />
          <Button title="Devam" kind="primary" onPress={() => setStep(4)} />
        </>
      ) : null}
      {step === 4 ? (
        <>
          <Txt variant="h1">Arama planı</Txt>
          <SearchPlanCard />
          <Button title="Devam" kind="primary" onPress={() => setStep(5)} />
          <Button title="Şimdilik atla" kind="ghost" onPress={() => setStep(5)} />
        </>
      ) : null}
      {step === 5 ? (
        <>
          <Txt variant="h1">{"Claude Desktop'a bağla"}</Txt>
          <ClaudeConnect />
          <Button title="Kurulumu bitir" kind="primary" icon="checkmark-done" onPress={finish} />
        </>
      ) : null}
      {back}
    </Screen>
  );
}
