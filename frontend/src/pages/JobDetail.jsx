import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Ban, ExternalLink, FileStack, ShieldAlert, Sparkles } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { Link } from 'react-router-dom';
import { isNoProvider } from '../lib/errors.js';
import { DecisionPill, ErrorBox, Loading, Notice, PageHead, Spinner } from '../components/ui.jsx';
import { evalOf } from '../lib/format.js';

export default function JobDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const { data: j, error, loading, reload } = useAsync(() => api.jobs.get(id), [id]);
  const [busy, setBusy] = useState('');
  const [noProv, setNoProv] = useState(false);

  if (loading && !j) return <div className="page"><PageHead title="İlan" back="/" /><Loading rows={3} /></div>;
  if (error || !j) return <div className="page"><PageHead title="İlan" back="/" /><ErrorBox error={error} onRetry={reload} /></div>;

  const e = evalOf(j);
  const ats = j.ats || {};
  async function run(kind, fn, ok) {
    setBusy(kind);
    try { await fn(); toast(ok); await reload(); } catch (er) { if (isNoProvider(er)) setNoProv(true); else toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function skip() {
    setBusy('skip');
    try { await api.jobs.patch(j.id, { status: 'skipped' }); toast('İlan geçildi.'); nav('/'); } catch (er) { toast(er.message, 'err'); setBusy(''); }
  }

  return (
    <div className="page" style={{ paddingBottom: 96 }}>
      <PageHead title={j.title} back="/" />
      <div className="stack">
        <div>
          <div className="card-title" style={{ fontSize: '1.125rem' }}>{j.company}</div>
          <div className="small muted">{j.location} · {j.source}{j.salary ? ` · ${j.salary}` : ''}</div>
        </div>

        <section className="card stack" aria-labelledby="ai-h">
          <div className="row">
            <h2 id="ai-h" className="grow">Yapay zeka değerlendirmesi</h2>
            <DecisionPill decision={e.decision} />
          </div>
          {e.decision ? (
            <>
              <div className="row"><div className="score" style={{ textAlign: 'left' }}>{e.score}</div><span className="muted small">/ 100</span>
                <div className="score-bar grow" role="img" aria-label={`Puan ${e.score} / 100`}><i style={{ width: `${e.score}%` }} /></div></div>
              <p>{e.reason}</p>
              {e.reasons.length > 0 && <ul className="small" style={{ margin: 0, paddingLeft: 20 }}>{e.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
              {e.risks.length > 0 && (
                <ul className="small" style={{ margin: 0, paddingLeft: 20 }}>{e.risks.map((r) => <li key={r}>{r}</li>)}</ul>
              )}
            </>
          ) : (
            <>
              <p className="muted small">Bu ilan henüz değerlendirilmedi.</p>
              {noProv && <Notice kind="warn">Bu iş için sağlayıcı atanmamış. <Link to="/saglayicilar">Sağlayıcılar ekranından ata</Link>.</Notice>}
              <button className="btn" disabled={busy === 'eval'} onClick={() => run('eval', () => api.jobs.evaluate(j.id), 'Değerlendirme tamamlandı.')}>
                {busy === 'eval' ? <Spinner /> : <Sparkles size={20} aria-hidden="true" />} Şimdi değerlendir
              </button>
            </>
          )}
        </section>

        <section className="card stack" aria-labelledby="ats-h">
          <div className="row"><h2 id="ats-h" className="grow">ATS sinyali</h2>{ats.score != null && <span className="score">{ats.score}</span>}</div>
          <p className="tiny muted">Kural tabanlı eşleşme, yalnızca bir sinyaldir. Karar yapay zeka ve senin elinde.</p>
          {[...(ats.signals || []), ...(ats.knockouts || [])].length > 0 && (
            <Notice kind="warn" icon={ShieldAlert}><strong>Dikkat (bilgi amaçlı):</strong> {[...(ats.signals || []), ...(ats.knockouts || [])].join(', ')}</Notice>
          )}
          {(ats.flags || []).length > 0 && <Notice kind="warn" icon={ShieldAlert}>{ats.flags.join(', ')}</Notice>}
          <div className="stack" style={{ gap: 8 }}>
            {(ats.matched || []).length > 0 && <div className="row wrap"><span className="small">Eşleşen:</span>{ats.matched.map((m) => <span key={m} className="pill pill-apply">{m}</span>)}</div>}
            {(ats.missing || []).length > 0 && <div className="row wrap"><span className="small">Eksik:</span>{ats.missing.map((m) => <span key={m} className="pill pill-skip">{m}</span>)}</div>}
          </div>
        </section>

        <section className="card stack" aria-labelledby="desc-h">
          <h2 id="desc-h">İlan açıklaması</h2>
          <p className="desc small">{j.description || 'Açıklama yok.'}</p>
        </section>

        <p className="hint" id="pkt-note">“Paket hazırla” Faz 3’te açılacak: ilana özel CV, cover letter ve form cevapları hazırlanacak. Şimdilik devre dışı.</p>
      </div>
      <div className="sticky-bar" role="group" aria-label="Eylemler">
        <button className="btn btn-primary" disabled aria-describedby="pkt-note"><FileStack size={20} aria-hidden="true" />Paket hazırla</button>
        <a className="btn" href={j.apply_url || j.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={20} aria-hidden="true" />İlana git<span className="sr-only"> (yeni sekmede açılır)</span></a>
        <button className="btn btn-danger" onClick={skip} disabled={busy === 'skip'}><Ban size={20} aria-hidden="true" />Geç</button>
      </div>
    </div>
  );
}
