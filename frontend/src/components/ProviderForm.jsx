import { useState } from 'react';
import { api } from '../lib/api.js';
import { Field, Notice, Spinner } from './ui.jsx';

import { PROVIDER_TYPES } from '../lib/providers.js';

export default function ProviderForm({ onAdded }) {
  const [type, setType] = useState('');
  const [mode, setMode] = useState('api_key');
  const [label, setLabel] = useState('');
  const [secret, setSecret] = useState('');
  const [model, setModel] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function submit(e) {
    e.preventDefault();
    if (!type) return setErr('Önce bir sağlayıcı seç.');
    setBusy(true); setErr('');
    try {
      const p = await api.ai.addProvider({ type, mode, label: label || PROVIDER_TYPES[type].label, secret: secret || undefined, model: model.trim() || undefined });
      setSecret(''); setLabel(''); setModel('');
      onAdded?.(p);
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }
  const t = PROVIDER_TYPES[type];
  return (
    <form className="stack" onSubmit={submit}>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack">
        <legend className="label" style={{ fontWeight: 600, marginBottom: 8 }}>Sağlayıcı</legend>
        <div className="row wrap">
          {Object.entries(PROVIDER_TYPES).map(([k, v]) => (
            <button type="button" key={k} className="chip" aria-pressed={type === k} onClick={() => setType(k)}>{v.label}</button>
          ))}
        </div>
      </fieldset>
      {type && (
        <>
          <div className="row">
            <button type="button" className="chip" aria-pressed={mode === 'api_key'} onClick={() => setMode('api_key')}>Anahtar</button>
            <button type="button" className="chip" aria-pressed={mode === 'cli'} onClick={() => setMode('cli')}>CLI / abonelik</button>
          </div>
          <Field label={mode === 'api_key' ? t.key : 'Abonelik token’ı (gerekliyse)'} id="secret" hint={mode === 'cli' ? t.cli : 'Anahtar şifreli saklanır, bir daha gösterilmez.'}>
            <input id="secret" className="input" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} required={mode === 'api_key'} />
          </Field>
          <Field label="Model (isteğe bağlı)" id="model" hint="Boş bırakırsan sağlayıcının varsayılanı kullanılır. Öneri seçebilir ya da kendin yazabilirsin.">
            <input id="model" className="input" list="model-list" value={model} onChange={(e) => setModel(e.target.value)} autoCapitalize="off" spellCheck="false" placeholder={t.models[0]} />
            <datalist id="model-list">{t.models.map((m) => <option key={m} value={m} />)}</datalist>
          </Field>
          <Field label="Etiket (isteğe bağlı)" id="label">
            <input id="label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder={t.label} />
          </Field>
        </>
      )}
      {err && <Notice kind="err">{err}</Notice>}
      <button className="btn btn-primary" disabled={busy || !type}>{busy && <Spinner />}Sağlayıcıyı ekle</button>
    </form>
  );
}
