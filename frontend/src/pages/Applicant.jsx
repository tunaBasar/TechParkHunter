import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { ErrorBox, Loading, Notice, PageHead, Spinner } from '../components/ui.jsx';

const TYPES = { email: 'email', phone: 'tel', linkedin: 'url', github: 'url', portfolio: 'url' };
const AUTO = { first_name: 'given-name', middle_name: 'additional-name', last_name: 'family-name', email: 'email', phone: 'tel', city: 'address-level2', postal_code: 'postal-code', country: 'country-name', address: 'street-address' };

/** Başvuran bilgileri: formlara girilecek iletişim verisi (CV başlığı da buradan). */
export default function Applicant() {
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(api.applicant.get, []);
  const [vals, setVals] = useState({});
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setVals(data.values || {}); }, [data]);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try { const r = await api.applicant.put(vals); setVals(r.values); toast('Kaydedildi.'); } catch (er) { toast(er.message, 'err'); } finally { setBusy(false); }
  }

  return (
    <div className="page">
      <PageHead title="Başvuran bilgileri" back="/ben" />
      {loading && !data ? <Loading rows={4} /> : error ? <ErrorBox error={error} onRetry={reload} /> : (
        <form className="stack" onSubmit={save}>
          <Notice>Bu bilgiler başvuru formlarına ve CV başlığına girer. Şifre ve TC kimlik numarası burada tutulmaz, otomasyon bu alanları hiç doldurmaz.</Notice>
          {(data.fields || []).map((f) => (
            <div key={f.key} className="stack" style={{ gap: 4 }}>
              <label className="small" htmlFor={`ap-${f.key}`}>{f.label}</label>
              <input id={`ap-${f.key}`} className="input" type={TYPES[f.key] || 'text'} autoComplete={AUTO[f.key] || 'off'}
                value={vals[f.key] || ''} onChange={(e) => setVals((v) => ({ ...v, [f.key]: e.target.value }))} />
            </div>
          ))}
          <button className="btn btn-primary" disabled={busy}>{busy ? <Spinner /> : <Save size={20} aria-hidden="true" />}Kaydet</button>
        </form>
      )}
    </div>
  );
}
