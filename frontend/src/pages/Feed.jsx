import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Inbox, RefreshCw } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { DecisionPill, Empty, ErrorBox, Loading, Notice, PageHead, Spinner } from '../components/ui.jsx';
import { evalOf } from '../lib/format.js';

const FILTERS = [
  ['all', 'Tümü'], ['apply', 'Başvur'], ['maybe', 'Belki'], ['skip', 'Geç'], ['new', 'Yeni'],
];

export default function Feed() {
  const [f, setF] = useState('all');
  const toast = useToast();
  const [collecting, setCollecting] = useState(false);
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
        <button className="btn icon-btn" onClick={collect} disabled={collecting} aria-label="İlanları şimdi topla">
          {collecting ? <Spinner label="Toplanıyor" /> : <RefreshCw size={20} aria-hidden="true" />}
        </button>
      </PageHead>
      {providers.data && providers.data.length === 0 && (
        <div style={{ marginBottom: 12 }}>
          <Notice kind="warn">Henüz yapay zeka sağlayıcısı yok, ilanlar değerlendirilemez. <Link to="/saglayicilar">Sağlayıcı ekle</Link></Notice>
        </div>
      )}
      <div className="chips" role="group" aria-label="Filtre">
        {FILTERS.map(([k, l]) => <button key={k} className="chip" aria-pressed={f === k} onClick={() => setF(k)}>{l}</button>)}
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
    </div>
  );
}
