import { useState } from 'react';
import { api } from '@/api';
import type { Provider } from '@/api/schemas';
import { errMsg } from '@/lib/format';
import { PROVIDER_TYPES } from '@/lib/providers';
import { Button, Chip, Field, Notice, Row, Stack, Txt } from '@/ui';

/** Yeni sağlayıcı: tür, mod, gizli anahtar/token, model, etiket. Anahtar sunucuda şifreli saklanır, geri dönmez. */
export default function ProviderForm({ onAdded }: { onAdded: (p: Provider) => void }) {
  const [type, setType] = useState('');
  const [mode, setMode] = useState<'api_key' | 'cli'>('api_key');
  const [label, setLabel] = useState('');
  const [secret, setSecret] = useState('');
  const [model, setModel] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const t = PROVIDER_TYPES[type];

  async function submit() {
    if (!type || !t) return setErr('Önce bir sağlayıcı seç.');
    if (mode === 'api_key' && !secret.trim()) return setErr('API anahtarını gir.');
    setBusy(true);
    setErr('');
    try {
      const p = await api.ai.addProvider({ type, mode, label: label.trim() || t.label, secret: secret.trim() || undefined, model: model.trim() || undefined });
      setSecret('');
      setLabel('');
      setModel('');
      onAdded(p);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Stack>
      <Txt variant="small" weight="700">Sağlayıcı</Txt>
      <Row style={{ flexWrap: 'wrap' }}>
        {Object.entries(PROVIDER_TYPES).map(([k, v]) => (
          <Chip key={k} label={v.label} selected={type === k} onPress={() => setType(k)} />
        ))}
      </Row>
      {t ? (
        <>
          <Row>
            <Chip label="API anahtarı" selected={mode === 'api_key'} onPress={() => setMode('api_key')} />
            <Chip label="CLI / abonelik" selected={mode === 'cli'} onPress={() => setMode('cli')} />
          </Row>
          <Field
            label={mode === 'api_key' ? t.key : 'Abonelik token’ı (gerekliyse)'}
            hint={mode === 'cli' ? t.cli : 'Anahtar şifreli saklanır, bir daha gösterilmez.'}
            value={secret}
            onChangeText={setSecret}
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="off"
            textContentType="none"
          />
          <Field label="Model (isteğe bağlı)" hint="Boş bırakırsan sağlayıcının varsayılanı kullanılır." value={model} onChangeText={setModel} autoCapitalize="none" autoCorrect={false} placeholder={t.models[0]} />
          <Row style={{ flexWrap: 'wrap' }}>
            {t.models.map((m) => (
              <Chip key={m} label={m} selected={model === m} onPress={() => setModel(m)} />
            ))}
          </Row>
          <Field label="Etiket (isteğe bağlı)" value={label} onChangeText={setLabel} placeholder={t.label} />
        </>
      ) : null}
      {err ? <Notice kind="err">{err}</Notice> : null}
      <Button title="Sağlayıcıyı ekle" kind="primary" icon="add" busy={busy} disabled={!type} onPress={submit} />
    </Stack>
  );
}
