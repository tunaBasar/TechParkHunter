import { useState } from 'react';
import { Platform, Share } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import type { Invite } from '@/api/schemas';
import { canRemoveUser, INVITE_LABEL, inviteMessage, inviteState, showFriends } from '@/lib/account';
import { useAuth } from '@/lib/auth';
import { errMsg, fmtDateTime } from '@/lib/format';
import { useAction, useRefresh } from '@/lib/hooks';
import { space } from '@/theme';
import { Button, Card, ConfirmSheet, Empty, ErrorBox, Field, ListRow, Loading, Pill, Row, Screen, SectionTitle, Stack, Txt, type Tone } from '@/ui';
import { useToast } from '@/ui/Toast';

const TONE: Record<string, Tone> = { unused: 'apply', used: 'info', expired: 'skip' };

export default function Friends() {
  const { user } = useAuth();
  if (!showFriends(user)) {
    return (
      <Screen>
        <Empty icon="lock-closed-outline" title="Bu işlem için yetkin yok.">Arkadaşlar ekranı yalnızca yöneticiye açık.</Empty>
      </Screen>
    );
  }
  return <FriendsBody />;
}

function FriendsBody() {
  const toast = useToast();
  const { user, server } = useAuth();
  const invites = useQuery({ queryKey: ['admin-invites'], queryFn: api.admin.invites });
  const users = useQuery({ queryKey: ['admin-users'], queryFn: api.admin.users });
  const refresh = useRefresh(() => Promise.all([invites.refetch(), users.refetch()]));
  const [note, setNote] = useState('');
  const [fresh, setFresh] = useState<Invite | null>(null);
  const [delUser, setDelUser] = useState<{ id: string | number; name: string } | null>(null);

  const create = useAction(() => api.admin.createInvite(note.trim()), {
    invalidate: [['admin-invites']],
    onSuccess: (r) => {
      setFresh(r);
      setNote('');
    },
  });
  const revoke = useAction((code: string) => api.admin.revokeInvite(code), { ok: 'Davet iptal edildi.', invalidate: [['admin-invites']] });
  const removeUser = useAction((id: string | number) => api.admin.removeUser(id), { ok: 'Kullanıcı silindi.', invalidate: [['admin-users']] });

  async function copy(code: string) {
    await Clipboard.setStringAsync(code);
    toast('Kod kopyalandı.');
  }
  async function share(code: string) {
    const message = inviteMessage(server, code);
    try {
      if (Platform.OS === 'web' && !(globalThis.navigator as Navigator | undefined)?.share) {
        await Clipboard.setStringAsync(message);
        toast('Mesaj kopyalandı.');
      } else await Share.share({ message });
    } catch (e) {
      toast(errMsg(e), 'err');
    }
  }

  return (
    <Screen refresh={refresh}>
      <SectionTitle>Yeni davet</SectionTitle>
      <Card>
        <Stack>
          <Field label="Not (isteğe bağlı)" value={note} onChangeText={setNote} hint="Kime verdiğini hatırlaman için." onSubmitEditing={() => create.mutate()} />
          <Button title="Davet oluştur" icon="person-add-outline" kind="primary" busy={create.isPending} onPress={() => create.mutate()} />
        </Stack>
      </Card>

      {fresh ? (
        <Card>
          <Stack>
            <Txt variant="small" muted>Davet kodu, 7 gün geçerli</Txt>
            <Txt variant="h1" selectable style={{ letterSpacing: 2 }}>{fresh.code}</Txt>
            <Row>
              <Button title="Kopyala" icon="copy-outline" onPress={() => void copy(fresh.code)} style={{ flex: 1 }} />
              <Button title="Paylaş" icon="share-outline" kind="primary" onPress={() => void share(fresh.code)} style={{ flex: 1 }} />
            </Row>
          </Stack>
        </Card>
      ) : null}

      <SectionTitle>Davetler</SectionTitle>
      {invites.isLoading ? <Loading /> : invites.isError ? <ErrorBox error={invites.error} onRetry={() => invites.refetch()} /> : (invites.data ?? []).length === 0 ? (
        <Txt muted>Henüz davet yok.</Txt>
      ) : (
        <Card style={{ paddingVertical: 0 }}>
          {(invites.data ?? []).map((i) => {
            const st = inviteState(i);
            return (
              <ListRow
                key={i.code}
                icon="ticket-outline"
                title={i.code}
                subtitle={`${i.note || 'Notsuz'} · ${st === 'used' ? 'Kullanıldı' : `Son gün ${fmtDateTime(i.expires_at)}`}`}
                right={
                  <Row gap={space.sm}>
                    <Pill label={INVITE_LABEL[st]} tone={TONE[st]} />
                    {st === 'unused' ? <Button small kind="ghost" title="İptal" onPress={() => revoke.mutate(i.code)} /> : null}
                  </Row>
                }
                onPress={st === 'unused' ? () => void copy(i.code) : undefined}
              />
            );
          })}
        </Card>
      )}

      <SectionTitle>Kullanıcılar</SectionTitle>
      {users.isLoading ? <Loading /> : users.isError ? <ErrorBox error={users.error} onRetry={() => users.refetch()} /> : (
        <Card style={{ paddingVertical: 0 }}>
          {(users.data ?? []).map((u) => (
            <ListRow
              key={String(u.id)}
              icon={u.is_admin ? 'shield-checkmark-outline' : 'person-outline'}
              title={u.name}
              subtitle={`${u.email} · ${u.last_seen ? `Son görülme ${fmtDateTime(u.last_seen)}` : 'Hiç girmedi'}`}
              right={canRemoveUser(user, u) ? <Button small kind="danger" title="Sil" onPress={() => setDelUser({ id: u.id, name: u.name })} /> : <Pill label="Sen" tone="primary" />}
            />
          ))}
        </Card>
      )}

      <ConfirmSheet
        visible={!!delUser}
        danger
        title="Kullanıcı silinsin mi?"
        text={`${delUser?.name ?? ''} ve tüm verisi kalıcı olarak silinir.`}
        confirmLabel="Sil"
        busy={removeUser.isPending}
        onClose={() => setDelUser(null)}
        onConfirm={() => {
          if (delUser) removeUser.mutate(delUser.id);
          setDelUser(null);
        }}
      />
    </Screen>
  );
}
