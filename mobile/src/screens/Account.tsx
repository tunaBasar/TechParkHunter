import { useState } from 'react';
import { Platform } from 'react-native';
import * as Sharing from 'expo-sharing';
import { File, Paths } from 'expo-file-system';
import { api } from '@/api';
import { apiUrl, authHeaders, requestBlob } from '@/api/client';
import { canSubmitDelete, MIN_PW, nextDeleteStep, type DeleteStep } from '@/lib/account';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { Button, Card, ConfirmSheet, Field, Notice, Screen, SectionTitle, Sheet, Stack, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

export default function Account() {
  const toast = useToast();
  const { user, server, signOut } = useAuth();
  const [cur, setCur] = useState('');
  const [next, setNext] = useState('');
  const [next2, setNext2] = useState('');
  const [pwErr, setPwErr] = useState('');
  const [askOut, setAskOut] = useState(false);
  const [step, setStep] = useState<DeleteStep>('idle');
  const [delPw, setDelPw] = useState('');
  const [delErr, setDelErr] = useState('');
  const [exporting, setExporting] = useState(false);

  const change = useAction(() => api.auth.changePassword(cur, next), {
    ok: 'Şifre değişti.',
    onSuccess: () => {
      setCur('');
      setNext('');
      setNext2('');
    },
    onError: (e) => {
      setPwErr(errMsg(e));
      return true;
    },
  });
  const remove = useAction(() => api.account.remove(delPw), {
    onSuccess: () => void signOut(),
    onError: (e) => {
      setDelErr(errMsg(e));
      return true;
    },
  });

  function submitPw() {
    setPwErr('');
    if (!cur) return setPwErr('Mevcut şifreni gir.');
    if (next.length < MIN_PW) return setPwErr(`Yeni şifre en az ${MIN_PW} karakter olmalı.`);
    if (next !== next2) return setPwErr('İki yeni şifre aynı değil.');
    change.mutate();
  }

  async function exportAll() {
    setExporting(true);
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
      setExporting(false);
    }
  }

  const closeDelete = () => {
    setStep(nextDeleteStep(step, 'cancel'));
    setDelPw('');
    setDelErr('');
  };

  return (
    <Screen>
      <Card>
        <Txt variant="title">{user?.name || 'Hesap'}</Txt>
        <Txt muted selectable>{user?.email ?? ''}</Txt>
        <Txt variant="tiny" muted selectable>{`Sunucu: ${server}`}</Txt>
      </Card>

      <SectionTitle>Şifre değiştir</SectionTitle>
      <Card>
        <Stack>
          <Field label="Mevcut şifre" value={cur} onChangeText={setCur} secureTextEntry autoCapitalize="none" autoComplete="current-password" />
          <Field label="Yeni şifre" value={next} onChangeText={setNext} secureTextEntry autoCapitalize="none" autoComplete="new-password" hint={`En az ${MIN_PW} karakter.`} />
          <Field label="Yeni şifre (tekrar)" value={next2} onChangeText={setNext2} secureTextEntry autoCapitalize="none" autoComplete="new-password" error={pwErr} onSubmitEditing={submitPw} />
          <Button title="Şifreyi değiştir" kind="primary" busy={change.isPending} onPress={submitPw} />
        </Stack>
      </Card>

      <SectionTitle>Verilerim</SectionTitle>
      <Card>
        <Txt variant="small" muted>Hayat Belgesi, Arama Profili, ayarlar ve başvuru geçmişi. Şifre ve API anahtarları dosyaya girmez.</Txt>
        <Button title="Dışa aktar (.zip)" icon="download-outline" busy={exporting} onPress={exportAll} />
      </Card>

      <SectionTitle>Oturum</SectionTitle>
      <Card>
        <Button title="Çıkış yap" kind="danger" icon="log-out-outline" onPress={() => setAskOut(true)} />
      </Card>

      <SectionTitle>Hesabı sil</SectionTitle>
      <Card>
        {user?.is_admin ? (
          <Txt variant="small" muted>Yönetici hesabı uygulamadan silinemez. Önce başka birini yönetici yapman gerekir, bunun için sunucuya bak.</Txt>
        ) : (
          <>
            <Txt variant="small" muted>Hesabın ve tüm verilerin sunucudan kalıcı olarak silinir. Geri alınamaz.</Txt>
            <Button title="Hesabımı sil" kind="danger" icon="trash-outline" onPress={() => setStep(nextDeleteStep(step, 'start'))} />
          </>
        )}
      </Card>

      <ConfirmSheet visible={askOut} danger title="Çıkış yapılsın mı?" text="Bu cihazın oturumu kapanır, bildirim kaydı silinir." confirmLabel="Çıkış yap" onClose={() => setAskOut(false)} onConfirm={() => { setAskOut(false); void signOut({ remote: true }); }} />
      <ConfirmSheet visible={step === 'confirm'} danger title="Hesap silinsin mi?" text="Hesabın, Hayat Belgen, başvuruların ve bağlı sağlayıcıların silinir. Önce verilerini dışa aktarmak isteyebilirsin." confirmLabel="Devam" onClose={closeDelete} onConfirm={() => setStep(nextDeleteStep(step, 'continue'))} />
      <Sheet visible={step === 'password'} title="Şifreni onayla" onClose={closeDelete}>
        <Stack>
          <Notice kind="warn">Bu son adım. Silinen hesap geri gelmez.</Notice>
          <Field label="Şifre" value={delPw} onChangeText={setDelPw} secureTextEntry autoCapitalize="none" autoComplete="current-password" error={delErr} />
          <Button title="Hesabımı kalıcı olarak sil" kind="danger" busy={remove.isPending} disabled={!canSubmitDelete(step, delPw)} onPress={() => { setDelErr(''); remove.mutate(); }} />
          <Button title="Vazgeç" kind="ghost" onPress={closeDelete} />
        </Stack>
      </Sheet>
    </Screen>
  );
}
