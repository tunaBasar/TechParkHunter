import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Inbox, Plus, RefreshCw, Sparkles } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { DecisionPill, Empty, ErrorBox, Field, Loading, Notice, PageHead, Sheet, Spinner } from '../components/ui.jsx';
import { isNoProvider } from '../lib/errors.js';
import { evalOf } from '../lib/format.js';

const FILTERS = [
  ['all', 'Tümü'], ['apply', 'Başvur'], ['maybe', 'Belki'], ['skip', 'Geç'], ['new', 'Yeni'],
];

export default function Feed() {
  const [f, setF] = useState('all');
  const toast = useToast();
  const nav = useNavigate();
  const [collecting, setCollecting] = useState(false);
  const [reeval, setReeval] = useState(false);
  const [noProv, setNoProv] = useState(false);
  async function reevaluate() {
    setReeval(true); setNoProv(false);
    try { await api.jobs.evaluateAll({ force: true, limit: 50 }); toast('Yeniden değerlendirme tamamlandı.'); reload(); }
    catch (e) { if (isNoProvider(e)) setNoProv(true); else toast(e.message, 'err'); } finally { setReeval(false); }
  }
  const [adding, setAdding] = useState(false);
  const [m, setM] = useState({ link: '', text: '', title: '', company: '', location: '' });
  const [addBusy, setAddBusy] = useState(false);
  const [addErr, setAddErr] = useState('');
  async function addJob(e) {
    e.preventDefault();
    if (!m.link.trim() && !m.text.trim()) return setAddErr('Bir link ya da ilan metni yapıştır.');
    setAddBusy(true); setAddErr('');
    try {
      const r = await api.jobs.manual({ url: m.link.trim() || undefined, text: m.text.trim() || undefined, title: m.title.trim() || undefined, company: m.company.trim() || undefined, location: m.location.trim() || undefined });
      setAdding(false); nav(`/ilan/${r.id}`);
    } catch (er) { setAddErr(er.message); } finally { setAddBusy(false); }
  }
  const providers = useAsync(api.ai.providers, []);
  const { data, error, loading, reload } = useAsync(() => api.jobs.list({ limit: 100 }), []);

  const all = data?.jobs || [];
  const rows = all.filter((j) => {
    const d = evalOf(j).decision;
    if (f === 'all') return j.status !== 'skipped' || d === 'skip';
    if (f === 'new') return j.status === 'new' && !d;
    return d === f;
  });

  async function collect() {
    setCollecting(true);
    try { await api.jobs.collect(); toast('Toplama tamamlandı.'); reload(); } catch (e) { toast(e.message, 'err'); } finally { setCollecting(false); }
  }

  return (
    <div className="page">
      <PageHead title="Yeni ilanlar">
        <button className="btn btn-sm" onClick={() => setAdding(true)}><Plus size={20} aria-hidden="true" />İlan ekle</button>
        <button className="btn icon-btn" onClick={collect} disabled={collecting} aria-label="İlanları şimdi topla">
          {collecting ? <Spinner label="Toplanıyor" /> : <RefreshCw size={20} aria-hidden="true" />}
        </button>
      </PageHead>
      {providers.data && providers.data.length === 0 && (
        <div style={{ marginBottom: 12 }}>
          <Notice kind="warn">Henüz yapay zeka sağlayıcısı yok, ilanlar değerlendirilemez. <Link to="/saglayicilar">Sağlayıcı ekle</Link></Notice>
        </div>
      )}
      {noProv && <div style={{ marginBottom: 12 }}><Notice kind="warn">Değerlendirme için sağlayıcı atanmamış. <Link to="/saglayicilar">Sağlayıcılar ekranından ata</Link>.</Notice></div>}
      <div className="chips" role="group" aria-label="Filtre">
        {FILTERS.map(([k, l]) => <button key={k} className="chip" aria-pressed={f === k} onClick={() => setF(k)}>{l}</button>)}
        <button className="chip" onClick={reevaluate} disabled={reeval}>{reeval ? <Spinner label="Değerlendiriliyor" /> : <Sparkles size={18} aria-hidden="true" />}Yeniden değerlendir</button>
      </div>
      {loading && !data ? <Loading /> : error ? <ErrorBox error={error} onRetry={reload} /> : rows.length === 0 ? (
        <Empty icon={Inbox} title="Bu filtrede ilan yok">Yeni ilanlar günde üç kez toplanır. Sağ üstten hemen toplatabilirsin.</Empty>
      ) : (
        <ul className="stack two-col" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {rows.map((j) => {
            const e = evalOf(j);
            return (
              <li key={j.id}>
                <Link to={`/ilan/${j.id}`} className="card stack" style={{ gap: 8 }}>
                  <div className="row" style={{ alignItems: 'flex-start' }}>
                    <div className="grow">
                      <div className="card-title">{j.title}</div>
                      <div className="small muted">{j.company} · {j.location}</div>
                    </div>
                    {e.score != null && <div className="score" aria-label={`Puan ${e.score}`}>{e.score}</div>}
                  </div>
                  <div className="row wrap">
                    <DecisionPill decision={e.decision} />
                    <span className="tiny muted">{j.source}</span>
                  </div>
                  {e.reason && <p className="small clamp2">{e.reason}</p>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {adding && (
        <Sheet title="İlan ekle" onClose={() => setAdding(false)}>
          <form className="stack" onSubmit={addJob}>
            <Field label="İlan linki" id="m-link" hint="LinkedIn, Kariyer.net vb.">
              <input id="m-link" className="input" type="url" inputMode="url" value={m.link} onChange={(e) => setM({ ...m, link: e.target.value })} placeholder="https://" />
            </Field>
            <Field label="ya da ilan metni" id="m-text">
              <textarea id="m-text" className="textarea" style={{ minHeight: 120 }} value={m.text} onChange={(e) => setM({ ...m, text: e.target.value })} />
            </Field>
            <Field label="Başlık (isteğe bağlı)" id="m-title"><input id="m-title" className="input" value={m.title} onChange={(e) => setM({ ...m, title: e.target.value })} /></Field>
            <Field label="Şirket (isteğe bağlı)" id="m-co"><input id="m-co" className="input" value={m.company} onChange={(e) => setM({ ...m, company: e.target.value })} /></Field>
            <Field label="Konum (isteğe bağlı)" id="m-loc"><input id="m-loc" className="input" value={m.location} onChange={(e) => setM({ ...m, location: e.target.value })} /></Field>
            {addErr && <Notice kind="err">{addErr}</Notice>}
            <button className="btn btn-primary" disabled={addBusy}>{addBusy && <Spinner />}Ekle ve incele</button>
          </form>
        </Sheet>
      )}
    </div>
  );
}
