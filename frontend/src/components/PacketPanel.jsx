import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, Download, Eye, FileStack, MonitorPlay, RefreshCw, Save } from 'lucide-react';
import { api } from '../lib/api.js';
import { getCv } from '../lib/cvCache.js';
import { useToast } from '../lib/hooks.js';
import { isNoProvider } from '../lib/errors.js';
import { ConfirmSheet, Notice, Spinner } from './ui.jsx';

const STATUS = { generating: 'Hazırlanıyor…', ready: 'Hazır', failed: 'Hata', applied: 'Başvuruldu' };

/** İlan detayındaki başvuru paketi bölümü: üret, durum, CV, cover letter, cevaplar, doldur. */
export default function PacketPanel({ job, onChanged }) {
  const nav = useNavigate();
  const toast = useToast();
  const [p, setP] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState('');
  const [cover, setCover] = useState('');
  const [answers, setAnswers] = useState([]);
  const [dupAsk, setDupAsk] = useState(false);

  function take(pk) {
    setP(pk);
    setCover(pk?.cover_letter || '');
    setAnswers(pk?.answers || []);
  }

  useEffect(() => {
    let alive = true;
    api.packets.forJob(job.id).then((pk) => alive && take(pk)).catch(() => {}).finally(() => alive && setLoaded(true));
    return () => { alive = false; };
  }, [job.id]);

  // Üretim sürerken yokla.
  useEffect(() => {
    if (p?.status !== 'generating') return undefined;
    const t = setInterval(async () => {
      try {
        const pk = await api.packets.get(p.id);
        if (pk.status !== 'generating') { take(pk); onChanged?.(); if (pk.status === 'ready') toast('Paket hazır.'); }
      } catch { /* sonraki turda tekrar */ }
    }, 2500);
    return () => clearInterval(t);
  }, [p?.id, p?.status, onChanged, toast]);

  async function create(force = false) {
    setBusy('create');
    try { take(await api.packets.create(job.id, force)); } catch (e) { toast(isNoProvider(e) ? 'CV/cover letter görevi için sağlayıcı atanmamış.' : e.message, 'err'); } finally { setBusy(''); }
  }
  async function save() {
    setBusy('save');
    try { take(await api.packets.patch(p.id, { cover_letter: cover, answers })); toast('Kaydedildi.'); } catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  }
  async function openCv(download) {
    setBusy('cv');
    try {
      const { blob } = await getCv(p.id, `${job.company} - ${job.title}`);
      const url = URL.createObjectURL(blob);
      if (download) {
        const a = document.createElement('a');
        a.href = url; a.download = `CV_${job.company || 'ilan'}.pdf`; a.click();
      } else window.open(url, '_blank', 'noopener');
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  }
  async function fill(confirm = false) {
    setBusy('fill');
    try {
      const r = await api.packets.fill(p.id, confirm);
      nav(`/canli/${r.session_id}`);
    } catch (e) {
      if (e.status === 409 && /daha önce başvurulmuş/.test(e.message)) setDupAsk(true);
      else toast(e.message, 'err');
    } finally { setBusy(''); }
  }
  async function markApplied() {
    if (!window.confirm('Bu ilana başvurduğunu kaydedeyim mi?')) return;
    setBusy('applied');
    try { take(await api.packets.applied(p.id)); toast('Başvuru kaydedildi.'); onChanged?.(); } catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  }

  if (!loaded) return <section className="card"><Spinner /></section>;

  return (
    <section className="card stack" aria-labelledby="pkt-h">
      <div className="row">
        <h2 id="pkt-h" className="grow">Başvuru paketi</h2>
        {p && <span className={`pill ${p.status === 'failed' ? 'pill-skip' : p.status === 'generating' ? 'pill-maybe' : 'pill-apply'}`}>{STATUS[p.status] || p.status}</span>}
      </div>
      {!p && (
        <>
          <p className="small muted">İlana özel CV (tek sayfa PDF), cover letter ve form cevapları Hayat Belgenden hazırlanır. Belgede olmayan hiçbir iddia eklenmez.</p>
          <button className="btn btn-primary" onClick={() => create()} disabled={busy === 'create'}>{busy === 'create' ? <Spinner /> : <FileStack size={20} aria-hidden="true" />}Paket hazırla</button>
        </>
      )}
      {p?.status === 'generating' && <p className="small muted" role="status"><Spinner /> CV, cover letter ve cevaplar yazılıp doğrulanıyor. Bu birkaç dakika sürebilir.</p>}
      {p?.status === 'failed' && (
        <>
          <Notice kind="warn">{p.error || 'Paket üretilemedi.'}</Notice>
          <button className="btn" onClick={() => create(true)} disabled={busy === 'create'}><RefreshCw size={20} aria-hidden="true" />Tekrar dene</button>
        </>
      )}
      {p && ['ready', 'applied'].includes(p.status) && (
        <>
          {(p.warnings || []).map((w) => <Notice key={w} kind="warn">{w}</Notice>)}
          <div className="row wrap">
            <button className="btn btn-sm" onClick={() => openCv(false)} disabled={busy === 'cv'}><Eye size={18} aria-hidden="true" />CV önizle</button>
            <button className="btn btn-sm" onClick={() => openCv(true)} disabled={busy === 'cv'}><Download size={18} aria-hidden="true" />CV indir</button>
            <span className="tiny muted">Dil: {p.lang === 'tr' ? 'Türkçe' : 'İngilizce'}</span>
          </div>

          {(p.removed || []).length > 0 && (
            <details>
              <summary className="small">Doğrulayıcının çıkardığı {p.removed.length} cümle</summary>
              <ul className="small" style={{ paddingLeft: 20 }}>
                {p.removed.map((r, i) => <li key={i}><s>{r.text}</s> <span className="tiny muted">({(r.reasons || []).join('; ')})</span></li>)}
              </ul>
            </details>
          )}

          {(p.rewrites || []).length > 0 && (
            <details>
              <summary className="small">Doğrulayıcının yeniden yazdığı {p.rewrites.length} cümle</summary>
              <ul className="small" style={{ paddingLeft: 20 }}>
                {p.rewrites.map((r, i) => <li key={i}><s>{r.from}</s> → {r.to} <span className="tiny muted">({(r.reasons || []).join('; ')})</span></li>)}
              </ul>
            </details>
          )}

          <label className="small" htmlFor="pkt-cover"><strong>Cover letter</strong></label>
          <textarea id="pkt-cover" className="textarea" value={cover} onChange={(e) => setCover(e.target.value)} disabled={p.status === 'applied'} />
          <h3 className="small" style={{ margin: 0 }}>Form cevapları</h3>
          {answers.map((a, i) => (
            <div key={a.key + i} className="stack" style={{ gap: 4 }}>
              <label className="tiny muted" htmlFor={`ans-${i}`}>{a.question || a.key}{a.source === 'profile' ? ' (Arama Profilinden)' : ''}</label>
              <textarea id={`ans-${i}`} className="textarea" style={{ minHeight: 72 }} value={a.answer} disabled={p.status === 'applied'}
                onChange={(e) => setAnswers((l) => l.map((x, j) => (j === i ? { ...x, answer: e.target.value } : x)))} />
            </div>
          ))}
          {(p.edit_warnings || []).length > 0 && (
            <Notice kind="warn"><strong>Düzenlemende Hayat Belgesinde bulunmayan ifadeler var:</strong><ul style={{ margin: 0, paddingLeft: 20 }}>{p.edit_warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice>
          )}
          {p.status === 'ready' && (
            <div className="stack" style={{ gap: 8 }}>
              <button className="btn" onClick={save} disabled={busy === 'save'}>{busy === 'save' ? <Spinner /> : <Save size={20} aria-hidden="true" />}Düzenlemeleri kaydet</button>
              <button className="btn btn-primary" onClick={() => fill(false)} disabled={busy === 'fill'}>{busy === 'fill' ? <Spinner /> : <MonitorPlay size={20} aria-hidden="true" />}Formu doldur</button>
              <p className="tiny muted">Form sunucudaki tarayıcıda doldurulur ve son adımda durur. “Başvur”a canlı görünümde sen basarsın.</p>
              <button className="btn btn-ghost btn-sm" onClick={markApplied} disabled={busy === 'applied'}><CheckCircle2 size={18} aria-hidden="true" />Başvurdum (elle kaydet)</button>
            </div>
          )}
          {p.status === 'applied' && <Notice>Başvuruldu: {new Date(p.applied_at).toLocaleString('tr-TR')}</Notice>}
        </>
      )}
      {dupAsk && (
        <ConfirmSheet title="Bu şirkete daha önce başvurdun" text={`${p.company} şirketine daha önce başvuru kaydı var. Yine de formu doldurayım mı?`}
          confirmLabel="Evet, doldur" busy={busy === 'fill'} onClose={() => setDupAsk(false)} onConfirm={() => { setDupAsk(false); fill(true); }} />
      )}
    </section>
  );
}
