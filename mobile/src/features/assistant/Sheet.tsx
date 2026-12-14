import { KeyboardAvoidingView, Modal, Platform, Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { GestureDetector, GestureHandlerRootView, usePanGesture } from 'react-native-gesture-handler';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { radius, space, useTheme } from '@/theme';
import { IconButton } from '@/ui';
import Chat from './Chat';

/** Bu kadar aşağı çekilince alt sayfa kapanır. */
export const PULL_CLOSE = 80;

/** Balona dokununca açılan yarım ekran sohbet. */
export default function AssistantSheet({ visible, onClose, onFull }: { visible: boolean; onClose: () => void; onFull: () => void }) {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  const pull = usePanGesture({
    runOnJS: true,
    onDeactivate: (e) => {
      if (e.translationY > PULL_CLOSE) onClose();
    },
  });
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose} statusBarTranslucent>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={{ flex: 1 }}>
          <Pressable accessibilityLabel="Kapat" testID="assistant-sheet-backdrop" style={[StyleSheet.absoluteFill, { backgroundColor: c.overlay }]} onPress={onClose} />
          <View style={{ flex: 1 }} pointerEvents="box-none" />
          <View
            accessibilityViewIsModal
            testID="assistant-sheet"
            style={{
              height: Math.round(height * 0.62),
              backgroundColor: c.bg,
              borderTopLeftRadius: radius.lg,
              borderTopRightRadius: radius.lg,
              overflow: 'hidden',
              paddingBottom: insets.bottom,
              width: '100%',
              maxWidth: 720,
              alignSelf: 'center',
            }}
          >
            <GestureDetector gesture={pull}>
              <View testID="assistant-sheet-grab" style={{ alignItems: 'center', paddingTop: space.sm }}>
                <View style={{ width: 40, height: 4, borderRadius: 2, backgroundColor: c.border }} />
              </View>
            </GestureDetector>
            <Chat actions={<IconButton icon="expand-outline" label="Tam ekran" onPress={onFull} />} />
          </View>
        </KeyboardAvoidingView>
      </GestureHandlerRootView>
    </Modal>
  );
}
