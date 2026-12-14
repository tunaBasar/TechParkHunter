import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, KeyboardAvoidingView, Platform, TextInput, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { useLocalSearchParams } from 'expo-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { AssistantMessage } from '@/api/schemas';
import { useAiName } from '@/lib/ai';
import { errMsg } from '@/lib/format';
import { radius, space, useTheme } from '@/theme';
import { Button, Chip, ConfirmSheet, ListRow, Notice, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

type Id = string | number;
export const MAX_LEN = 4000;

export default function Assistant() {
  const { c } = useTheme();
  const toast = useToast();
  const qc = useQueryClient();
  const aiName = useAiName();
  const params = useLocalSearchParams<{ job?: string }>();
  const [jobId, setJobId] = useState<string | null>(params.job ? String(params.job) : null);
  const [threadId, setThreadId] = useState<Id | null>(null);
  const [msgs, setMsgs] = useState<AssistantMessage[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState('');
  const [showHist, setShowHist] = useState(false);
  const [del, setDel] = useState<{ id: Id; title: string } | null>(null);
  const list = useRef<FlatList<AssistantMessage>>(null);

  const job = useQuery({ queryKey: ['job', jobId], queryFn: () => api.jobs.get(jobId as string), enabled: !!jobId });
  const threads = useQuery({ queryKey: ['assistant-threads'], queryFn: api.assistant.threads, enabled: showHist });

  useEffect(() => {
    list.current?.scrollToEnd?.({ animated: true });
  }, [msgs.length, busy]);

  const jobTitle = job.data ? [job.data.title, job.data.company].filter(Boolean).join(' · ') : 'İlan';

  async function send(raw?: string) {
    const t = (raw ?? text).trim();
    if (!t || busy) return;
    setReason('');
    setBusy(true);
    const tmp: AssistantMessage = { id: `tmp-${Date.now()}`, role: 'user', text: t, created_at: '' };
    setMsgs((m) => [...m, tmp]);
    setText('');
    try {
      const r = await api.assistant.send({ text: t, thread_id: threadId, job_id: jobId });
      setThreadId(r.thread_id);
      setMsgs((m) => [...m, r.message]);
      void qc.invalidateQueries({ queryKey: ['assistant-threads'] });
    } catch (e) {
      setMsgs((m) => m.filter((x) => x.id !== tmp.id));
      setText(t);
      if (e instanceof ApiError && e.status === 409) setReason(e.message);
      else toast(errMsg(e), 'err');
    } finally {
      setBusy(false);
    }
  }

  function fresh() {
    setThreadId(null);
    setMsgs([]);
    setReason('');
    setShowHist(false);
  }

  async function open(id: Id) {
    try {
      const t = await api.assistant.thread(id);
      setThreadId(t.id);
      setMsgs(t.messages);
      setJobId(t.job_id != null ? String(t.job_id) : null);
      setReason('');
      setShowHist(false);
    } catch (e) {
      toast(errMsg(e), 'err');
    }
  }

  async function remove() {
    if (!del) return;
    const id = del.id;
    setDel(null);
    try {
      await api.assistant.remove(id);
      if (String(threadId) === String(id)) fresh();
      await qc.invalidateQueries({ queryKey: ['assistant-threads'] });
      toast('Sohbet silindi.');
    } catch (e) {
      toast(errMsg(e), 'err');
    }
  }

  async function copy(t: string) {
    await Clipboard.setStringAsync(t);
    toast('Kopyalandı');
  }

  const suggestions = [...(jobId ? ['Bu ilana başvurayım mı?'] : []), 'Gelen cevaplara bak', 'Bu hafta neye odaklanayım?'];

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: c.bg }} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
      <Row style={{ padding: space.md, justifyContent: 'space-between' }}>
        <Button small icon="add" title="Yeni sohbet" onPress={fresh} />
        <Button small kind="ghost" icon="time-outline" title={showHist ? 'Sohbete dön' : 'Geçmiş'} onPress={() => setShowHist(!showHist)} />
      </Row>
      {jobId ? (
        <View style={{ paddingHorizontal: space.md, paddingBottom: space.sm, alignItems: 'flex-start' }}>
          <Chip label={jobTitle} icon="briefcase-outline" selected onPress={() => setJobId(null)} />
        </View>
      ) : null}
      {showHist ? (
        <FlatList
          style={{ flex: 1 }}
          data={threads.data ?? []}
          keyExtractor={(t) => String(t.id)}
          ListEmptyComponent={<Txt muted style={{ padding: space.lg }}>{threads.isLoading ? 'Yükleniyor' : 'Henüz sohbet yok.'}</Txt>}
          renderItem={({ item }) => (
            <ListRow
              icon="chatbubble-outline"
              title={item.title || 'Sohbet'}
              onPress={() => void open(item.id)}
              right={<Button small kind="ghost" icon="trash-outline" title="Sil" accessibilityLabel="Sohbeti sil" onPress={() => setDel({ id: item.id, title: item.title })} />}
            />
          )}
        />
      ) : (
        <FlatList
          ref={list}
          style={{ flex: 1 }}
          contentContainerStyle={{ padding: space.md, gap: space.sm, flexGrow: 1 }}
          data={msgs}
          keyExtractor={(m) => String(m.id)}
          keyboardShouldPersistTaps="handled"
          ListEmptyComponent={
            <View style={{ gap: space.md, paddingTop: space.xl }}>
              <Txt variant="h2">Ne konuşalım?</Txt>
              <Txt muted>{aiName} ilanların, başvuruların ve gelen cevapların üzerinden yardım eder. Hiçbir şey göndermez.</Txt>
              <Row style={{ flexWrap: 'wrap' }}>
                {suggestions.map((s) => (
                  <Chip key={s} label={s} onPress={() => void send(s)} />
                ))}
              </Row>
            </View>
          }
          renderItem={({ item }) => {
            const mine = item.role === 'user';
            return (
              <View style={{ alignItems: mine ? 'flex-end' : 'flex-start' }}>
                <View
                  style={{
                    maxWidth: '88%',
                    backgroundColor: mine ? c.primary : c.surface,
                    borderColor: c.border,
                    borderWidth: mine ? 0 : 1,
                    borderRadius: radius.md,
                    padding: space.md,
                    gap: space.xs,
                  }}
                >
                  <Txt color={mine ? 'onPrimary' : undefined} selectable>{item.text}</Txt>
                </View>
                {mine ? null : <Button small kind="ghost" icon="copy-outline" title="Kopyala" onPress={() => void copy(item.text)} />}
              </View>
            );
          }}
          ListFooterComponent={
            busy ? (
              <Row style={{ paddingTop: space.sm }}>
                <ActivityIndicator color={c.primary} testID="typing" />
                <Txt muted>{aiName} yazıyor</Txt>
              </Row>
            ) : undefined
          }
        />
      )}
      {reason ? (
        <View style={{ paddingHorizontal: space.md }}>
          <Notice kind="warn">{reason}</Notice>
        </View>
      ) : null}
      <Row style={{ padding: space.md, alignItems: 'flex-end', backgroundColor: c.surface, borderTopWidth: 1, borderTopColor: c.border }}>
        <TextInput
          testID="assistant-input"
          value={text}
          onChangeText={setText}
          placeholder="Bir şey sor"
          placeholderTextColor={c.faint}
          multiline
          maxLength={MAX_LEN}
          accessibilityLabel="Mesaj"
          style={{ flex: 1, maxHeight: 120, color: c.text, backgroundColor: c.bg, borderColor: c.border, borderWidth: 1, borderRadius: radius.md, paddingHorizontal: space.md, paddingVertical: space.sm }}
        />
        <Button kind="primary" title="Gönder" disabled={!text.trim() || busy} onPress={() => void send()} />
      </Row>
      <ConfirmSheet
        visible={!!del}
        title="Sohbet silinsin mi?"
        text={del?.title || 'Bu sohbet ve mesajları silinir.'}
        confirmLabel="Sil"
        danger
        onConfirm={() => void remove()}
        onClose={() => setDel(null)}
      />
    </KeyboardAvoidingView>
  );
}
