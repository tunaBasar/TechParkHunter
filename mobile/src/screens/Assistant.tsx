import { useEffect } from 'react';
import { KeyboardAvoidingView, Platform } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import Chat from '@/features/assistant/Chat';
import { chat } from '@/features/assistant/store';
import { useTheme } from '@/theme';

export { MAX_LEN } from '@/features/assistant/Chat';

/** Tam ekran asistan. Balonun alt sayfasıyla aynı sohbeti sürdürür. */
export default function Assistant() {
  const { c } = useTheme();
  const params = useLocalSearchParams<{ job?: string }>();
  const job = params.job ? String(params.job) : null;
  useEffect(() => {
    if (job && chat.get().jobId !== job) chat.set({ jobId: job });
  }, [job]);
  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: c.bg }} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
      <Chat />
    </KeyboardAvoidingView>
  );
}
