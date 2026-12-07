import { useEffect, useState } from 'react';
import { FileText, ScanSearch } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../components/Toast';
import { Chips, ScoreBadge } from './Jobs';

// LinkedIn / Kariyer.net vb. bir ilanı yapıştırıp CV uyumunu ölçmek ve ilana
// özel CV almak için. Toplayıcılar gelene kadar en hızlı yol bu.
function AtsCheck() {
  const { showToast } = useToast();
  const [form, setForm] = useState({ title: '', location: '', text: '' });
  const [result, setResult] = useState(null);
  const [checking, setChecking] = useState(false);
  const [building, setBuilding] = useState(false);

  useEffect(() => {
    document.title = 'TechPark Hunter | ATS Kontrol';
  }, []);

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const handleCheck = async () => {
    setChecking(true);
    try {
      setResult(await api.atsCheck(form));
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setChecking(false);
    }
  };

  const handleCv = async () => {
    setBuilding(true);
    try {
      const r = await api.atsCv({ ...form, lang: result?.lang });
      if (!r.render.fits_one_page) showToast('CV tek sayfaya sığmadı, kontrol et', 'warning');
      window.open(r.pdf_url, '_blank');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setBuilding(false);
    }
  };

  const t = result?.tailored;

  return (
    <div className="fade-in">
      <div className="page-header">
        <h2>ATS Kontrol</h2>
        <p>Bir ilan metnini yapıştır: CV'nin anahtar kelime uyumunu, eksikleri ve eleyici şartları gör, ilana özel CV al.</p>
      </div>

      <div className="card ats-form">
        <div className="ats-form-row">
          <input className="input" placeholder="İlan başlığı (ör. Junior Backend Developer)" value={form.title} onChange={set('title')} />
          <input className="input" placeholder="Konum (ör. İzmir, Hibrit / Remote)" value={form.location} onChange={set('location')} />
        </div>
        <textarea
          className="input ats-textarea"
          placeholder="İlan metnini buraya yapıştır..."
          value={form.text}
          onChange={set('text')}
        />
        <div className="ats-form-actions">
          <button type="button" className="btn btn-primary" onClick={handleCheck} disabled={checking || form.text.length < 50}>
            <ScanSearch size={16} />
            {checking ? 'Kontrol ediliyor...' : 'Kontrol et'}
          </button>
          {result && (
            <button type="button" className="btn btn-secondary" onClick={handleCv} disabled={building}>
              <FileText size={16} />
              {building ? 'Hazırlanıyor...' : 'İlana özel CV üret'}
            </button>
          )}
        </div>
      </div>

      {t && (
        <div className="card ats-result">
          <div className="ats-score-row">
            <ScoreBadge score={t.score} base={result.base.score} />
            <div>
              <strong>İlana özel CV: {t.score}</strong> · mevcut CV: {result.base.score} · dil: {result.lang.toUpperCase()}
              {t.required_years != null && ` · istenen deneyim: ${t.required_years}+ yıl`}
            </div>
          </div>
          {t.knockouts.length > 0 && (<><h4>Eleyici</h4><Chips items={t.knockouts} kind="error" max={20} /></>)}
          {t.flags.length > 0 && (<><h4>Dikkat</h4><Chips items={t.flags} kind="warning" max={20} /></>)}
          <h4>Eşleşen ({t.matched_labels.length})</h4>
          <Chips items={t.matched_labels} kind="success" max={40} />
          {t.missing_in_cv_but_in_inventory_labels.length > 0 && (
            <>
              <h4>CV'ye eklenebilir (envanterde var)</h4>
              <Chips items={t.missing_in_cv_but_in_inventory_labels} kind="info" max={40} />
            </>
          )}
          {t.missing_entirely_labels.length > 0 && (
            <>
              <h4>Gerçekten eksik (CV'ye yazılamaz)</h4>
              <Chips items={t.missing_entirely_labels} kind="muted" max={40} />
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default AtsCheck;
