import * as Clipboard from 'expo-clipboard';
import { Button, Card, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';
import { appOrigin } from './install';

export const EXTENSION_HINT = 'Eklenti ayarında sunucu adresi olarak bu adresi gir.';

/** Eklenti satırı: uygulamanın adresini kopyalar. */
export default function ExtensionRow() {
  const toast = useToast();
  const origin = appOrigin();
  return (
    <Card>
      <Txt variant="title">Eklenti</Txt>
      <Txt variant="small" muted>{EXTENSION_HINT}</Txt>
      <Txt selectable>{origin}</Txt>
      <Button
        small
        icon="copy-outline"
        title="Adresi kopyala"
        style={{ alignSelf: 'flex-start' }}
        onPress={() => void Clipboard.setStringAsync(origin).then(() => toast('Kopyalandı'))}
      />
    </Card>
  );
}
