import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, ChevronRight, FileText, IdCard, Link2, Search, Trash2, Upload, X } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { Empty, ErrorBox, Loading, PageHead, Spinner } from '../components/ui.jsx';
import { fmtDate, fmtSize } from '../lib/format.js';

function EnrichStatus({ s }) {
  const errs = s.last?.errors || [];
  let text = 'Henüz taranmadı';
  if (s.running) text = 'Taranıyor…';
  else if (s.last?.error) text = `Hata: ${s.last.error}`;
  else if (s.last) text = `${s.last.read ?? 0} link okundu, ${s.last.suggestions ?? 0} öneri`;
  return (
    <div className="small muted" role="status" style={{ marginBottom: 8 }}>
      <p>Durum: {text}</p>
      {errs.length > 0 && (
        <ul style={{ margin: '4px 0 0', paddingLeft: 20, overflowWrap: 'anywhere' }}>
          {errs.slice(0, 3).map((e) => <li key={e.url}>{e.url}: {e.error}</li>)}
          {errs.length > 3 && <li>ve {errs.length - 3} hata daha</li>}
        </ul>
      )}
    </div>
  );
}

export default function Me() {
  const toast = useToast();
  const docs = useAsync(api.knowledge.docs, []);
  const sug = useAsync(api.knowledge.suggestions, []);
  const st = useAsync(api.knowledge.enrichStatus, []);
  const [busy, setBusy] = useState('');

  async function upload(e) {
    const f = e.target.files?.[0];
    if (!f) return;
    setBusy('up');
    try { await api.knowledge.upload(f); toast('Dosya yüklendi.'); docs.reload(); } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); e.target.value = ''; }
  }
  async function remove(d) {
    if (!window.confirm(`“${d.filename}” silinsin mi?`)) return;
    try { await api.knowledge.remove(d.id); docs.reload(); } catch (er) { toast(er.message, 'err'); }
  }
  async function enrich() {
    setBusy('en');
    try { await api.knowledge.enrich(); toast('Linkler taranıyor, öneriler birazdan burada olacak.'); setTimeout(() => { sug.reload(); st.reload(); }, 1500); } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function decide(s, ok) {
    try { await api.knowledge.decide(s.id, ok); toast(ok ? 'Belgene eklendi.' : 'Reddedildi.'); sug.reload(); } catch (er) { toast(er.message, 'err'); }
  }
  const pending = (sug.data || []).filter((s) => s.status === 'pending');

  return (
    <div className="page">
      <PageHead title="Ben" />
      <Link to="/basvuran" className="card row" style={{ minHeight: 56, marginBottom: 12 }}>
        <IdCard size={22} aria-hidden="true" /><span className="grow card-title">Başvuran bilgileri</span><ChevronRight size={20} aria-hidden="true" />
      </Link>
      <h2 className="section-title" style={{ marginTop: 4 }}>Hayat Belgesi dosyaları</h2>
      <div className="stack">
        <label className="btn btn-block" style={{ cursor: 'pointer' }}>
          {busy === 'up' ? <Spinner /> : <Upload size={20} aria-hidden="true" />} Dosya yükle (.md, .txt, .pdf)
          <input type="file" accept=".md,.txt,.pdf" className="sr-only" onChange={upload} />
        </label>
        {docs.loading && !docs.data ? <Loading rows={2} /> : docs.error ? <ErrorBox error={docs.error} onRetry={docs.reload} /> : (docs.data || []).length === 0 ? (
          <Empty icon={FileText} title="Henüz belge yok">Hayat Belgeni yükle, tüm CV ve yazılar bundan beslenir.</Empty>
        ) : (
          <div className="card">
            {docs.data.map((d) => (
              <div className="list-item" key={d.id}>
                <FileText size={22} aria-hidden="true" />
                <div className="grow"><div className="card-title" style={{ overflowWrap: 'anywhere' }}>{d.filename}</div><div className="tiny muted">{fmtSize(d.size)} · {fmtDate(d.created_at)}</div></div>
                <button className="btn btn-ghost icon-btn" onClick={() => remove(d)} aria-label={`${d.filename} dosyasını sil`}><Trash2 size={20} aria-hidden="true" /></button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="row" style={{ margin: '20px 0 8px' }}>
        <h2 className="section-title grow" style={{ margin: 0 }}>Zenginleştirme önerileri</h2>
        <button className="btn btn-sm" onClick={enrich} disabled={busy === 'en'}>{busy === 'en' ? <Spinner /> : <Search size={18} aria-hidden="true" />}Linkleri tara</button>
      </div>
      <p className="hint" style={{ marginBottom: 8 }}>Belgendeki linkler (GitHub, portfolyo, Medium) okunup öneri çıkarılır. Her ekleme senin onayınla girer.</p>
      {st.data && <EnrichStatus s={st.data} />}
      {sug.loading && !sug.data ? <Loading rows={2} /> : sug.error ? <ErrorBox error={sug.error} onRetry={sug.reload} /> : pending.length === 0 ? (
        <p className="muted small">Bekleyen öneri yok.</p>
      ) : (
        <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {pending.map((s) => (
            <li key={s.id} className="card stack" style={{ gap: 10 }}>
              <p>{s.text}</p>
              <a className="tiny row" href={s.source_url} target="_blank" rel="noopener noreferrer" style={{ overflowWrap: 'anywhere' }}><Link2 size={14} aria-hidden="true" />{s.source_url}</a>
              <div className="row">
                <button className="btn btn-primary grow" onClick={() => decide(s, true)}><Check size={20} aria-hidden="true" />Kabul</button>
                <button className="btn grow" onClick={() => decide(s, false)}><X size={20} aria-hidden="true" />Ret</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
