import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { ErrorBox, Loading, PageHead, Spinner } from '../components/ui.jsx';
import { fmtDate } from '../lib/format.js';

export default function ProfilePrompt() {
  const { data, error, loading, reload } = useAsync(api.profile.get, []);
  const toast = useToast();
  const [text, setText] = useState('');
  const [saved, setSaved] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) { setText(data.text || ''); setSaved(data.text || ''); } }, [data]);
  const dirty = text !== saved;

  async function save() {
    setBusy(true);
    try { await api.profile.put(text); setSaved(text); toast('Arama Profili kaydedildi.'); } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  }
  return (
    <div className="page" style={{ paddingBottom: 80 }}>
      <PageHead title="Arama Profili" />
      {loading && !data ? <Loading rows={2} /> : error ? <ErrorBox error={error} onRetry={reload} /> : (
        <div className="stack">
          <p className="muted small">Her yapay zeka işine eklenen kalıcı yönerge. Şehir, maaş, başlangıç durumu, hariç şirketler, yazım tarzı gibi tercihlerini düz yazıyla yaz. Kodda bu tercihlerden hiçbiri gömülü değildir.</p>
          <div className="field">
            <label htmlFor="pp">Arama Profili metni</label>
            <textarea id="pp" className="textarea big" value={text} onChange={(e) => setText(e.target.value)} />
            <span className="hint">{text.length} karakter{data?.updated_at ? ` · son kayıt ${fmtDate(data.updated_at)}` : ''}</span>
          </div>
        </div>
      )}
      <div className="sticky-bar"><button className="btn btn-primary" onClick={save} disabled={!dirty || busy}>{busy ? <Spinner /> : <Save size={20} aria-hidden="true" />}{dirty ? 'Kaydet' : 'Kaydedildi'}</button></div>
    </div>
  );
}
