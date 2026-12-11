import { useState } from 'react';
import { Image, Platform, StyleSheet, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { api } from '@/api';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/format';
import { MIN_PW, validateRegister, validateSetup } from '@/lib/account';
import { DEFAULT_SERVER, normalizeServer } from '@/lib/storage';
import { Button, Field, Notice, Screen, Stack, Txt } from '@/ui';
import { space, useTheme } from '@/theme';

/**
 * Giriş: sunucu adresi (değiştirilebilir) -> GET /auth/status ->
 * kurulmamışsa kurulum (POST /auth/setup), değilse e-posta + şifre (POST /auth/login)
 * ya da davet koduyla kayıt (POST /auth/register).
 */
export default function Login() {
  const auth = useAuth();
  const insets = useSafeAreaInsets();
  const { c } = useTheme();
  const [server, setServer] = useState(auth.server || DEFAULT_SERVER);
  const [editing, setEditing] = useState(false);
  // Web'de sunucu aynı köken; adres alanı yalnızca "Gelişmiş" altında.
  const [advanced, setAdvanced] = useState(Platform.OS !== 'web' || server !== DEFAULT_SERVER);
  const [register, setRegister] = useState(false);
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [code, setCode] = useState('');
  const [invite, setInvite] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [fieldErr, setFieldErr] = useState('');

  const srv = normalizeServer(server);
  const status = useQuery({ queryKey: ['auth-status', srv], queryFn: () => api.auth.status(srv), enabled: !!srv && !editing, retry: false });
  const setup = status.data?.initialized === false;
  const signup = setup || register;

  async function submit() {
    setErr('');
    setFieldErr('');
    let bad: string | null;
    if (setup) bad = validateSetup({ setup_code: code, name, email, password: pw, password2: pw2 }, !!status.data?.setup_code_required);
    else if (register) bad = validateRegister({ invite_code: invite, name, email, password: pw, password2: pw2 });
    else bad = !email.trim() ? 'E-postanı gir.' : !pw ? 'Şifreni gir.' : null;
    if (bad) return setFieldErr(bad);
    setBusy(true);
    try {
      const em = email.trim();
      const r = setup
        ? await api.auth.setup(srv, { setup_code: code.trim(), email: em, name: name.trim(), password: pw })
        : register
          ? await api.auth.register(srv, { invite_code: invite.trim(), email: em, name: name.trim(), password: pw })
          : await api.auth.login(srv, em, pw);
      await auth.signIn(srv, r.token, r.user, { fresh: setup });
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
          <View style={[styles.logo, { backgroundColor: c.primary }]}>
            <Image source={require('../../assets/android-icon-foreground.png')} style={styles.logoImg} accessibilityIgnoresInvertColors accessible={false} />
          </View>
          <Txt variant="h1">TechPark Hunter</Txt>
          {setup || register ? <Txt muted>{setup ? 'Yönetici hesabı' : 'Yeni hesap'}</Txt> : null}
        </View>

        {advanced ? (
        <View style={styles.box}>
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
        </View>
        ) : null}

        {!editing && status.isError ? (
          <Notice kind="err" action={<Button small title="Tekrar dene" icon="refresh" onPress={() => status.refetch()} />}>
            {errMsg(status.error)}
          </Notice>
        ) : null}

        {!editing && status.data ? (
          <View style={styles.box}>
            <Stack>
              {setup && status.data.setup_code_required ? (
                <Field
                  label="Kurulum kodu"
                  value={code}
                  onChangeText={setCode}
                  autoCapitalize="none"
                  autoCorrect={false}
                  hint="data/setup_code.txt"
                />
              ) : null}
              {register && !setup ? <Field label="Davet kodu" value={invite} onChangeText={setInvite} autoCapitalize="none" autoCorrect={false} /> : null}
              {signup ? <Field label="Ad" value={name} onChangeText={setName} autoComplete="name" textContentType="name" returnKeyType="next" /> : null}
              <Field
                label="E-posta"
                value={email}
                onChangeText={setEmail}
                autoCapitalize="none"
                autoCorrect={false}
                keyboardType="email-address"
                inputMode="email"
                autoComplete="email"
                textContentType="emailAddress"
                returnKeyType="next"
              />
              <Field
                label="Şifre"
                value={pw}
                onChangeText={setPw}
                secureTextEntry
                autoCapitalize="none"
                autoComplete={signup ? 'new-password' : 'current-password'}
                textContentType={signup ? 'newPassword' : 'password'}
                onSubmitEditing={signup ? undefined : submit}
                returnKeyType={signup ? 'next' : 'go'}
                hint={signup ? `En az ${MIN_PW} karakter` : undefined}
                error={!signup ? fieldErr : undefined}
              />
              {signup ? (
                <Field label="Şifre tekrar" value={pw2} onChangeText={setPw2} secureTextEntry autoCapitalize="none" autoComplete="new-password" error={fieldErr} onSubmitEditing={submit} />
              ) : null}
              {err ? <Notice kind="err">{err}</Notice> : null}
              <Button title={setup ? 'Kurulumu tamamla' : register ? 'Kayıt ol' : 'Giriş yap'} kind="primary" busy={busy} onPress={submit} />
              {!setup ? (
                <Button
                  kind="ghost"
                  title={register ? 'Hesabım var, giriş yap' : 'Davet kodum var'}
                  onPress={() => {
                    setRegister((v) => !v);
                    setErr('');
                    setFieldErr('');
                  }}
                />
              ) : null}
            </Stack>
          </View>
        ) : null}
        {!advanced ? (
          <View style={styles.box}>
            <Button small kind="ghost" title="Sunucu adresini değiştir" onPress={() => setAdvanced(true)} style={{ alignSelf: 'flex-start' }} />
          </View>
        ) : null}
        {!editing && status.isLoading ? <Txt muted>Sunucuya bağlanılıyor</Txt> : null}
      </Screen>
    </View>
  );
}

const styles = StyleSheet.create({
  head: { alignItems: 'flex-start', gap: space.xs, marginTop: space.xxl, marginBottom: space.md, width: '100%', maxWidth: 420, alignSelf: 'center' },
  logo: { width: 40, height: 40, borderRadius: 8, marginBottom: space.md, overflow: 'hidden' },
  logoImg: { width: 56, height: 56, marginLeft: -8, marginTop: -8 },
  box: { width: '100%', maxWidth: 420, alignSelf: 'center' },
});
