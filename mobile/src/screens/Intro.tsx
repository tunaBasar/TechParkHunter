import { useEffect, useState } from 'react';
import { Modal, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { getItem, setItem } from '@/lib/storage';
import { space, useTheme } from '@/theme';
import { Button, Txt } from '@/ui';

const KEY = 'tph_intro_seen';

export const INTRO_LINES = [
  ['İlanları senin için bulur.', 'Teknoparklar, LinkedIn ve iş sitelerinden her gün toplar.'],
  ['Yapay zeka CV’ni hazırlar.', 'Her uygun ilan için puan verir, CV ve ön yazıyı Hayat Belgenden yazar.'],
  ['Gönder’e sen basarsın.', 'Formu doldurur ama senin onayın olmadan hiçbir şey gitmez.'],
] as const;

/** İlk açılışta bir kez görünen tek ekranlık açıklama. */
export default function Intro() {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  const [show, setShow] = useState(false);
  useEffect(() => {
    getItem(KEY).then((v) => setShow(!v)).catch(() => {});
  }, []);
  const close = () => {
    setShow(false);
    void setItem(KEY, '1');
  };
  return (
    <Modal visible={show} animationType="fade" onRequestClose={close} statusBarTranslucent>
      <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: insets.top + space.xxl * 2, paddingBottom: insets.bottom + space.xl, paddingHorizontal: space.xl, justifyContent: 'space-between' }}>
        <View style={{ gap: space.xxl, maxWidth: 480, width: '100%', alignSelf: 'center' }}>
          <Txt variant="h1">TechPark Hunter</Txt>
          {INTRO_LINES.map(([t, d]) => (
            <View key={t} style={{ gap: space.xs }}>
              <Txt variant="h2">{t}</Txt>
              <Txt muted>{d}</Txt>
            </View>
          ))}
        </View>
        <Button kind="primary" title="Başla" onPress={close} style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }} />
      </View>
    </Modal>
  );
}
