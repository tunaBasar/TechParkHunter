import { useState } from 'react';
import { Image, Platform, StyleSheet, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/format';
import { DEFAULT_SERVER, normalizeServer } from '@/lib/storage';
import { Button, Card, Field, Notice, Screen, Stack, Txt } from '@/ui';
import { space } from '@/theme';

const MIN_PW = 10;

/**
 * Giriş: sunucu adresi (değiştirilebilir) -> GET /auth/status ->
 * kurulmamışsa kurulum kodu + yeni şifre (POST /auth/setup), değilse şifre (POST /auth/login).
 */
export default function Login() {
  const auth = useAuth();
  const insets = useSafeAreaInsets();
  const [server, setServer] = useState(auth.server || DEFAULT_SERVER);
  const [editing, setEditing] = useState(false);
  // Web'de sunucu aynı köken; adres alanı yalnızca "Gelişmiş" altında.
  const [advanced, setAdvanced] = useState(Platform.OS !== 'web' || server !== DEFAULT_SERVER);
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [fieldErr, setFieldErr] = useState('');

  const srv = normalizeServer(server);
  const status = useQuery({ queryKey: ['auth-status', srv], queryFn: () => api.auth.status(srv), enabled: !!srv && !editing, retry: false });
  const setup = status.data?.initialized === false;

  async function submit() {
    setErr('');
    setFieldErr('');
    if (setup) {
      if (status.data?.setup_code_required && !code.trim()) return setFieldErr('Kurulum kodunu gir.');
      if (pw.length < MIN_PW) return setFieldErr(`Şifre en az ${MIN_PW} karakter olmalı.`);
      if (pw !== pw2) return setFieldErr('İki şifre aynı değil.');
    } else if (!pw) return setFieldErr('Şifreni gir.');
    setBusy(true);
    try {
      const r = setup ? await api.auth.setup(srv, pw, code.trim()) : await api.auth.login(srv, pw);
      await auth.signIn(srv, r.token, { fresh: setup });
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ flex: 1, paddingTop: insets.top }}>
      <Screen>
        <View style={styles.head}>
          <Image source={require('../../assets/icon.png')} style={styles.logo} accessibilityIgnoresInvertColors accessible={false} />
          <Txt variant="h1">TechPark Hunter</Txt>
          <Txt muted style={{ textAlign: 'center' }}>
            {setup ? 'İlk kurulum: sunucudaki kurulum kodunu gir ve kendine bir şifre oluştur.' : 'Devam etmek için giriş yap.'}
          </Txt>
        </View>

        {advanced ? (
        <Card>
          {editing ? (
            <Stack>
              <Field
                label="Sunucu adresi"
                value={server}
                onChangeText={setServer}
                autoCapitalize="none"
                autoCorrect={false}
                keyboardType="url"
                inputMode="url"
                hint={`Varsayılan: ${DEFAULT_SERVER}`}
              />
              <Button title="Bağlan" kind="primary" onPress={() => setEditing(false)} />
              <Button title="Varsayılana dön" kind="ghost" onPress={() => setServer(DEFAULT_SERVER)} />
            </Stack>
          ) : (
            <Stack gap={space.sm}>
              <Txt variant="small" muted>Sunucu</Txt>
              <Txt weight="600" selectable>{srv}</Txt>
              <Button small title="Değiştir" icon="create-outline" kind="ghost" onPress={() => setEditing(true)} style={{ alignSelf: 'flex-start' }} />
            </Stack>
          )}
        </Card>
        ) : null}

        {!editing && status.isError ? (
          <Notice kind="err" action={<Button small title="Tekrar dene" icon="refresh" onPress={() => status.refetch()} />}>
            {errMsg(status.error)}
          </Notice>
        ) : null}

        {!editing && status.data ? (
          <Card>
            <Stack>
              {setup && status.data.setup_code_required ? (
                <Field
                  label="Kurulum kodu"
                  value={code}
                  onChangeText={setCode}
                  autoCapitalize="none"
                  autoCorrect={false}
                  hint="Kod sunucuda data/setup_code.txt dosyasında ya da API günlüğünde."
                />
              ) : null}
              <Field
                label={setup ? 'Yeni şifre' : 'Şifre'}
                value={pw}
                onChangeText={setPw}
                secureTextEntry
                autoCapitalize="none"
                autoComplete={setup ? 'new-password' : 'current-password'}
                textContentType={setup ? 'newPassword' : 'password'}
                onSubmitEditing={setup ? undefined : submit}
                returnKeyType={setup ? 'next' : 'go'}
                hint={setup ? `En az ${MIN_PW} karakter.` : undefined}
                error={!setup ? fieldErr : undefined}
              />
              {setup ? (
                <Field label="Şifre (tekrar)" value={pw2} onChangeText={setPw2} secureTextEntry autoCapitalize="none" autoComplete="new-password" error={fieldErr} onSubmitEditing={submit} />
              ) : null}
              {err ? <Notice kind="err">{err}</Notice> : null}
              <Button title={setup ? 'Şifreyi oluştur' : 'Giriş yap'} kind="primary" busy={busy} onPress={submit} />
            </Stack>
          </Card>
        ) : null}
        {!advanced ? <Button small kind="ghost" title="Gelişmiş: sunucu adresi" icon="settings-outline" onPress={() => setAdvanced(true)} style={{ alignSelf: 'center' }} /> : null}
        {!editing && status.isLoading ? <Txt muted style={{ textAlign: 'center' }}>Sunucuya bağlanılıyor…</Txt> : null}
      </Screen>
    </View>
  );
}

const styles = StyleSheet.create({
  head: { alignItems: 'center', gap: space.sm, marginTop: space.xl, marginBottom: space.md },
  logo: { width: 72, height: 72, borderRadius: 18, marginBottom: space.sm },
});
