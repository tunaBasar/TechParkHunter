import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, FileUp, Upload } from 'lucide-react';
import { api, sourceList } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { TASKS } from '../lib/tasks.js';
import ProviderForm from '../components/ProviderForm.jsx';
import { Field, Notice, Spinner, Switch } from '../components/ui.jsx';
import { fmtSize } from '../lib/format.js';

const STEPS = ['Yapay zeka', 'Hayat Belgesi', 'Arama Profili', 'Kaynaklar'];

export default function Wizard() {
  const nav = useNavigate();
  const toast = useToast();
  const [step, setStep] = useState(0);
  const providers = useAsync(api.ai.providers, []);
  const docs = useAsync(api.knowledge.docs, []);
  const profile = useAsync(api.profile.get, []);
  const sources = useAsync(api.jobs.sources, []);
  const [text, setText] = useState(null);
  const [busy, setBusy] = useState(false);

  const hasProvider = (providers.data || []).length > 0;
  const hasDoc = (docs.data || []).length > 0;
  const profileText = text ?? profile.data?.text ?? '';

  async function onAdded(p) {
    const route = Object.fromEntries(TASKS.map(([k]) => [k, p.id]));
    try { await api.ai.setRouting(route); } catch { /* sonra Sağlayıcılar ekranından atanır */ }
    toast('Sağlayıcı eklendi, tüm görevler ona atandı.');
    providers.reload();
  }
  async function upload(e) {
    const f = e.target.files?.[0];
    if (!f) return;
    setBusy(true);
    try { await api.knowledge.upload(f); docs.reload(); } catch (er) { toast(er.message, 'err'); } finally { setBusy(false); e.target.value = ''; }
  }
  async function saveProfile() {
    setBusy(true);
    try { await api.profile.put(profileText); setStep(3); } catch (er) { toast(er.message, 'err'); } finally { setBusy(false); }
  }
  async function toggle(s, enabled) {
    try { await api.jobs.setSource(s.id, { enabled }); sources.reload(); } catch (er) { toast(er.message, 'err'); }
  }

  return (
    <div className="page" style={{ paddingTop: 20, paddingBottom: 40 }}>
      <div className="stack">
        <div className="steps" role="img" aria-label={`Adım ${step + 1} / ${STEPS.length}: ${STEPS[step]}`}>
          {STEPS.map((s, i) => <span key={s} className={i <= step ? 'on' : ''} />)}
        </div>
        <p className="tiny muted">Adım {step + 1} / {STEPS.length}</p>

        {step === 0 && (
          <>
            <h1>Yapay zeka sağlayıcısı ekle</h1>
            <p className="muted">Varsayılan sağlayıcı yok. Kendi anahtarınla ya da aboneliğinle bir tane ekle. Sonra Sağlayıcılar ekranından görev bazında değiştirebilirsin.</p>
            {hasProvider && (
              <Notice icon={CheckCircle2}>
                Ekli: {providers.data.map((p) => p.label).join(', ')}. İstersen başka bir tane daha ekleyebilir ya da devam edebilirsin.
              </Notice>
            )}
            <div className="card"><ProviderForm onAdded={onAdded} /></div>
            <button className="btn btn-primary" disabled={!hasProvider} onClick={() => setStep(1)}>Devam</button>
            {!hasProvider && <p className="hint">Devam etmek için bir sağlayıcı ekle.</p>}
          </>
        )}

        {step === 1 && (
          <>
            <h1>Hayat Belgeni yükle</h1>
            <p className="muted">Yaptığın her şeyin anlatıldığı belge: .md, .txt ya da .pdf. CV ve cover letter yalnızca bu belgedeki bilgilerle yazılır.</p>
            <label className="btn btn-block" style={{ cursor: 'pointer' }}>
              {busy ? <Spinner /> : <Upload size={20} aria-hidden="true" />} Dosya seç
              <input type="file" accept=".md,.txt,.pdf" onChange={upload} className="sr-only" />
            </label>
            <div className="card">
              {(docs.data || []).length === 0 && <p className="muted small">Henüz dosya yok.</p>}
              {(docs.data || []).map((d) => (
                <div className="list-item" key={d.id}><FileUp size={20} aria-hidden="true" /><span className="grow">{d.filename}</span><span className="tiny muted">{fmtSize(d.size)}</span></div>
              ))}
            </div>
            <button className="btn btn-primary" disabled={!hasDoc} onClick={() => setStep(2)}>Devam</button>
            <button className="btn btn-ghost" onClick={() => setStep(2)}>Şimdilik atla</button>
          </>
        )}

        {step === 2 && (
          <>
            <h1>Arama Profili</h1>
            <p className="muted">Ne aradığını düz yazıyla anlat: şehir, maaş beklentisi, başlangıç tarihi, hariç tutulacak şirketler, yazım tarzı. Her yapay zeka işine eklenir.</p>
            <Field label="Arama Profili metni" id="prof">
              <textarea id="prof" className="textarea" value={profileText} onChange={(e) => setText(e.target.value)} placeholder="Örn: Ankara ve uzaktan. Junior pozisyonlar. Savunma sanayi hariç." />
            </Field>
            <button className="btn btn-primary" onClick={saveProfile} disabled={busy}>{busy && <Spinner />}Kaydet ve devam</button>
            <button className="btn btn-ghost" onClick={() => setStep(3)}>Şimdilik atla</button>
          </>
        )}

        {step === 3 && (
          <>
            <h1>Kaynakları aç</h1>
            <p className="muted">İlanların toplanacağı siteler. Girişli kaynakların oturumu sunucudaki tarayıcıda açılır, sonra Kaynaklar ekranından durumunu görürsün.</p>
            <div className="card">
              {sourceList(sources.data).map((s) => (
                <div className="list-item" key={s.id}>
                  <span className="grow card-title">{s.name}</span>
                  <Switch checked={!!s.enabled} onChange={(v) => toggle(s, v)} label={`${s.name} kaynağı`} />
                </div>
              ))}
            </div>
            <button className="btn btn-primary" onClick={() => nav('/', { replace: true })}>Kurulumu bitir</button>
          </>
        )}
        {step > 0 && <button className="btn btn-ghost" onClick={() => setStep(step - 1)}>Geri</button>}
      </div>
    </div>
  );
}
