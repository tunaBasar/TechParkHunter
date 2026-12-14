import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, FlatList, TextInput, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { AssistantMessage } from '@/api/schemas';
import { useAiName } from '@/lib/ai';
import { errMsg } from '@/lib/format';
import { radius, space, useTheme } from '@/theme';
import { Button, Chip, ConfirmSheet, ListRow, Notice, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { chat, resetChat, useChat, type Id } from './store';

export const MAX_LEN = 4000;

/** Sohbet gövdesi: /asistan sayfası ve balonun alt sayfası bunu paylaşır. */
export default function Chat({ actions }: { actions?: ReactNode }) {
  const { c } = useTheme();
  const toast = useToast();
  const qc = useQueryClient();
  const aiName = useAiName();
  const { jobId, threadId, msgs, busy, reason } = useChat();
  const [text, setText] = useState('');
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
    const s = chat.get();
    if (!t || s.busy) return;
    const tmp: AssistantMessage = { id: `tmp-${Date.now()}`, role: 'user', text: t, created_at: '' };
    chat.set({ reason: '', busy: true, msgs: [...s.msgs, tmp] });
    setText('');
    try {
      const r = await api.assistant.send({ text: t, thread_id: s.threadId, job_id: s.jobId });
      chat.set((x) => ({ threadId: r.thread_id, msgs: [...x.msgs, r.message] }));
      void qc.invalidateQueries({ queryKey: ['assistant-threads'] });
    } catch (e) {
      chat.set((x) => ({ msgs: x.msgs.filter((m) => m.id !== tmp.id) }));
      setText(t);
      if (e instanceof ApiError && e.status === 409) chat.set({ reason: e.message });
      else toast(errMsg(e), 'err');
    } finally {
      chat.set({ busy: false });
    }
  }

  function fresh() {
    resetChat();
    setShowHist(false);
  }

  async function open(id: Id) {
    try {
      const t = await api.assistant.thread(id);
      chat.set({ threadId: t.id, msgs: t.messages, jobId: t.job_id != null ? String(t.job_id) : null, reason: '' });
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
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <Row style={{ padding: space.md, justifyContent: 'space-between' }}>
        <Button small icon="add" title="Yeni sohbet" onPress={fresh} />
        <Row>
          <Button small kind="ghost" icon="time-outline" title={showHist ? 'Sohbete dön' : 'Geçmiş'} onPress={() => setShowHist(!showHist)} />
          {actions}
        </Row>
      </Row>
      {jobId ? (
        <View style={{ paddingHorizontal: space.md, paddingBottom: space.sm, alignItems: 'flex-start' }}>
          <Chip label={jobTitle} icon="briefcase-outline" selected onPress={() => chat.set({ jobId: null })} />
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
    </View>
  );
}
